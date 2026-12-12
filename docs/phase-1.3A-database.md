# Phase 1.3A SQLite storage and migration

This document records the financial schema and legacy migration. Fresh databases and the verified saved file use schema v7. Explicit upgrades add reports in v2, the registry in v3, native extraction in v4, structure in v5, scoped narrative persistence in v6 and an optional source-bound vector set in v7. FTS5 indexes are per-request memory artifacts. Pair backups with the matching original-file tree. [Authorized saved v6 verification](phase-2.2A-chunking.md#authorized-saved-v6-checkpoint) · [Disposable v7 migration and rollback](phase-2.2B-semantic-retrieval.md#migration-and-recovery)

## From case blobs to relational history

Phase 2.2C keeps v7 as the current version and anchors it to the permanent embedding migration identity. D2 releases are signed, content-addressed private bundles alongside the application. Recover a still-authorized D2 release independently of the financial database. Preserve its release pin, signatures, exact originals and reviewed page texts. [D2 release and recovery](phase-2.2C-authoritative-knowledge.md#release-rights-and-recovery)

Phase 1.2 kept one `cases(id TEXT PRIMARY KEY, payload TEXT NOT NULL)` row per case. The JSON payload held company metadata, all statements, and assigned and unassigned Benford samples. The separate `period_revisions(id, case_id, payload, archived_at)` table stored old statement snapshots without a foreign key. A list or small edit loaded a whole case payload.

Phase 1.3A models cases, statements, samples and revisions as separate tables. Think of company data as a dimension, annual statements as facts keyed by reporting scope, and Benford samples as optional inputs to the financial analysis. Statement amounts, provenance and candidate Moneycontrol observations have flexible shapes, so they remain JSON at the statement level. Observation arrays for submitted samples are stored separately from sample metadata. The statement year-end month remains available for comparability checks. The repository produces the same Pydantic objects consumed by the financial engine. Deterministic financial interpretations and scores are recalculated from those inputs.

```mermaid
erDiagram
    COMPANIES ||--|{ FINANCIAL_STATEMENTS : owns
    COMPANIES ||--o{ DIGIT_SAMPLES : owns
    FINANCIAL_STATEMENTS o|--o| DIGIT_SAMPLES : scopes_annual_sample
    COMPANIES ||--o{ PERIOD_REVISIONS : retains
    COMPANIES {
        text id PK
        text universe
        text symbol
        text company
        text sector
        text company_type
        text altman_variant
    }
    FINANCIAL_STATEMENTS {
        text case_id PK,FK
        text basis PK
        text currency PK
        int fiscal_year PK
        int end_month
        int position
        json payload
        json observations
    }
    DIGIT_SAMPLES {
        int id PK
        text case_id FK
        text basis FK
        text currency FK
        int fiscal_year FK
        int position
        json metadata
        json observations
    }
    PERIOD_REVISIONS {
        int id PK
        text case_id FK
        text basis
        text currency
        int fiscal_year
        text archived_at
        json payload
    }
    SCHEMA_MIGRATIONS {
        int version PK
        text description
        text applied_at
        text backup_file
    }
```

## Schema version 1

The following DDL is defined in `backend/store_schema.py`. Position columns preserve legacy statement and annual sample order. An unassigned sample uses SQL null scope fields. Its JSON metadata preserves any legacy values on the original sample. Annual samples have an exact composite foreign key to a statement. Revisions reference the case so an archived version can outlive replacement of the current period.

```sql
CREATE TABLE companies (
        id TEXT NOT NULL PRIMARY KEY,
        company TEXT NOT NULL,
        symbol TEXT NOT NULL,
        universe TEXT NOT NULL CHECK (universe IN ('Listed', 'IPO')),
        sector TEXT NOT NULL,
        company_type TEXT NOT NULL CHECK (company_type IN (
            'unclassified', 'public_manufacturing', 'nonfinancial_nonmanufacturing', 'financial')),
        altman_variant TEXT CHECK (altman_variant IN ('fal', 'original', 'nonmanufacturing')),
        CHECK (id = universe || ':' || symbol)
    ) WITHOUT ROWID;

CREATE TABLE financial_statements (
        case_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        basis TEXT NOT NULL CHECK (basis IN ('Standalone', 'Consolidated')),
        currency TEXT NOT NULL CHECK (currency GLOB '[A-Z][A-Z][A-Z]'),
        fiscal_year INTEGER NOT NULL CHECK (fiscal_year BETWEEN 1900 AND 2199),
        end_month INTEGER CHECK (end_month BETWEEN 1 AND 12),
        position INTEGER NOT NULL CHECK (position >= 0),
        payload TEXT NOT NULL CHECK (json_valid(payload) AND json_type(payload) = 'object'),
        observations TEXT NOT NULL CHECK (json_valid(observations) AND json_type(observations) = 'array'),
        PRIMARY KEY (case_id, basis, currency, fiscal_year)
    ) WITHOUT ROWID;

CREATE TABLE digit_samples (
        id INTEGER PRIMARY KEY,
        case_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        basis TEXT,
        currency TEXT,
        fiscal_year INTEGER,
        position INTEGER,
        metadata TEXT NOT NULL CHECK (json_valid(metadata) AND json_type(metadata) = 'object'),
        observations TEXT NOT NULL CHECK (json_valid(observations) AND json_type(observations) = 'array'),
        CHECK ((fiscal_year IS NULL AND basis IS NULL AND currency IS NULL AND position IS NULL)
            OR (fiscal_year IS NOT NULL AND basis IS NOT NULL AND currency IS NOT NULL
                AND position IS NOT NULL AND position >= 0)),
        FOREIGN KEY (case_id, basis, currency, fiscal_year)
            REFERENCES financial_statements(case_id, basis, currency, fiscal_year) ON DELETE CASCADE
    );

CREATE UNIQUE INDEX digit_samples_annual
        ON digit_samples(case_id, basis, currency, fiscal_year) WHERE fiscal_year IS NOT NULL;

CREATE UNIQUE INDEX digit_samples_unassigned ON digit_samples(case_id) WHERE fiscal_year IS NULL;

CREATE TABLE period_revisions (
        id INTEGER PRIMARY KEY,
        case_id TEXT NOT NULL REFERENCES companies(id) ON DELETE RESTRICT,
        basis TEXT NOT NULL CHECK (basis IN ('Standalone', 'Consolidated')),
        currency TEXT NOT NULL CHECK (currency GLOB '[A-Z][A-Z][A-Z]'),
        fiscal_year INTEGER NOT NULL CHECK (fiscal_year BETWEEN 1900 AND 2199),
        archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        payload TEXT NOT NULL CHECK (json_valid(payload) AND json_type(payload) = 'object')
    );

CREATE INDEX period_revisions_scope
        ON period_revisions(case_id, basis, currency, fiscal_year, id);

CREATE TABLE schema_migrations (
        version INTEGER PRIMARY KEY,
        description TEXT NOT NULL,
        applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        backup_file TEXT
    );
```

## Query paths and indexes

| Query | Index or access path |
| --- | --- |
| List saved cases | A covering scan of statement keys computes latest year, basis preference, series length and currency tie-break. Primary-key searches retrieve at most the latest and immediately preceding fiscal year of the winning series. The query omits Benford arrays and candidate statement observations. |
| Company history or matching merge period | The statement primary key starts with case ID and supports exact scope resolution and series-year range scans. Ordinary detail omits raw candidate observations. Full history can sort by stored position to match the established API. |
| Annual Benford retrieval | `digit_samples_annual` enforces one sample per period and supports scoped range reads. The dedicated history route reads no statement measurements. `digit_samples_unassigned` enforces one legacy sample per case. |
| Archived evidence by case and period | `period_revisions_scope` supports case and period prefix searches. A case-wide archive can still sort chronologically by ID. |

`EXPLAIN QUERY PLAN` tests verify primary-key searches for the latest statement join and year-range access via the financial statement key, annual sample index and revision index. The case list still visits statement keys to calculate series tie-breaks. No duplicate secondary index was added for the statement primary key.

## WAL, transactions and runtime

- The pinned `pysqlite3` wheel supplies SQLite 3.54.1 on the verified Windows environment. The application requires SQLite 3.51.3 or later because the original 3.51.0 runtime is affected by SQLite's documented WAL-reset bug. [SQLite WAL documentation](https://sqlite.org/wal.html#the_wal_reset_bug)
- Every operation opens and closes its own connection. Foreign keys are enforced per connection. The busy timeout is 10,000 ms, `synchronous=FULL` is selected for durable commits, and passive automatic checkpoints use 1,000 pages. FULL performs an extra WAL sync at commit. NORMAL can reduce write latency at the cost of losing recent commits after a power or system failure. [SQLite synchronous and checkpoint pragmas](https://sqlite.org/pragma.html)
- Multi-query reads use a deferred transaction to keep their view coherent. Imports, sample replacement, case updates and revision archives use `BEGIN IMMEDIATE` and commit as a unit. A conflict rolls back the complete batch.
- Readers and a writer can overlap. SQLite still serializes writers. Long reads can delay checkpoint completion and grow the WAL. Use local disk and avoid manually removing WAL or shared-memory files. [SQLite WAL concurrency](https://sqlite.org/wal.html#concurrency)

## Upgrade and recovery

1. Stop any process running the old backend with the same database. Install the updated Python dependencies.
2. Optionally create and verify an operator backup using the command below. The app will independently create a new verified sibling backup during a legacy upgrade.
3. Run the migration command or start FastAPI. FastAPI runs the schema check during startup.
4. SQLite acquires the writer reservation and takes the backup using the SQLite backup API. Migration reads the legacy Pydantic models, writes normalized records, checks canonical round trips and counts, retains archive IDs and timestamps, and checks foreign keys. It replaces the old tables in the same transaction and records version 1. A failed transaction leaves the legacy tables in place. Subsequent startup at version 1 verifies the recorded schema and enables WAL if needed. Unrecognized schemas fail with an error.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m backend.database backup data\finforensics.sqlite3 data\pre-upgrade.sqlite3
.venv\Scripts\python.exe -m backend.database migrate data\finforensics.sqlite3
```

To recover, copy a verified snapshot into a **new** destination with the backup command. The command refuses an existing destination. Point `FINFORENSICS_DB` at the recovered path. If restoring legacy behavior, launch the Phase 1.2 source checkpoint against the separate recovered copy. Phase 1.3A will migrate a legacy copy on startup. Keep the live database and backups until recovery has been verified. [SQLite Online Backup API](https://sqlite.org/backup.html)

```cmd
.venv\Scripts\python.exe -m backend.database backup data\checkpoints\20261202-180311\finforensics.pre-phase13a.sqlite3 data\finforensics-recovered.sqlite3
set FINFORENSICS_DB=data\finforensics-recovered.sqlite3
```

The local pre-migration checkpoint is `data/checkpoints/20261202-180311/`. It contains the source ZIP with a checksum manifest, the SQLite backups and the original schema and record inventory. The default live file is `data/finforensics.sqlite3`. The operator backup recorded 1 case, 46 financial statements, 0 annual samples, 0 unassigned samples and 46 revisions. The separate Phase 1.2 browser test file was backed up and left in its legacy format.

The live migration committed at schema version 1 with WAL enabled. It retained 1 company, 46 financial statements and 46 revisions. The live file had no digit samples. The canonical case payload matched. Both INR reporting series reproduced all their analysis results across 23 years each. All archive payloads, IDs and timestamps matched, `integrity_check` returned `ok`, and `foreign_key_check` returned no violations. Reopening the database produced one migration history row. The automatic migration backup is `data/finforensics.sqlite3.pre-v1-20261202T124815665640Z.sqlite3`. Full local verification details are in `data/checkpoints/20261202-180311/live-migration-verification.json`.

## Performance baseline

`scripts/benchmark_database.py` loads the trusted, unchanged Phase 1.2 repository from the source checkpoint. It creates fresh temporary databases with the same 16 synthetic cases, two series of 24 statements per case, and four eligible 12,000-amount samples per case. Each median uses seven timed iterations after one warm-up. The benchmark measures repository operations only. The legacy path uses its bundled Python SQLite 3.51.0 in DELETE journal mode. The Phase 1.3A path uses SQLite 3.54.1 in WAL/FULL mode. Differences therefore include the schema, data-access path and driver/journal configuration.

| Operation | Phase 1.2 | Phase 1.3A |
| --- | ---: | ---: |
| List inputs used by the dashboard | 467.59 ms | 4.62 ms |
| Long case detail inputs, including submitted samples | 28.31 ms | 42.46 ms |
| Retrieve one annual sample | 28.35 ms | 10.66 ms |
| Add one financial statement | 41.96 ms | 6.73 ms |
| Merge an existing financial statement | 36.82 ms | 3.40 ms |
| Writer elapsed time during a held read snapshot | 159.59 ms | 17.97 ms |
| Writer committed before the held reader was released at 150 ms | No | Yes |
| Database file size after identical workloads | 16,879,616 bytes | 17,801,216 bytes |

The detail read was slower in this run. It still hydrates the case's full financial history and samples to retain the existing response. The normalized fixture used about 5.5% more disk. The snapshot check used one reader and one writer. It does not establish maximum load or hardware-independent latency.

```cmd
.venv\Scripts\python.exe -m scripts.benchmark_database --legacy-checkpoint data\checkpoints\20261202-180311\phase12-source.zip
```

## Verification and limitations

- The complete Python suite passed **66 tests**, including all 61 Phase 1.2 tests and five database regressions. The new tests cover canonical legacy migration with annual and unassigned samples, repeated startup, rollback on invalid archive data, financial and API equivalence, foreign keys, uniqueness, query plans, concurrent WAL snapshots, atomic imports and backups of committed WAL rows. A separate local check completed 40 overlapping startup calls against ten fresh temporary databases.
- TypeScript checks, the Next.js production build, Python dependency consistency and the top-level npm dependency check completed. Pytest emitted the existing Starlette TestClient deprecation warning. npm listed two extraneous packages in the installed tree and exited successfully.
- Live HTTP checks used a migrated copy of the existing database. The production frontend, CORS, migrated list/detail results, synthetic CSV upload, annual digit retrieval and CSV/XLSX exports passed. Chrome loaded the migrated saved case and switched from consolidated to standalone history. Both the financial view and scoped export links rendered.

SQLite retains a single write lock per file. Backups and archives consume disk space. The migration frees the old table pages for reuse and does not automatically compact the file. Full details and exports can still materialize long histories and submitted sample vectors. Opening an old database can require enough time and disk for the backup and transactional conversion.

A future PostgreSQL migration can retain the existing financial engine and repository contract while moving JSON fields to JSONB where useful, filling SQL constraints from the current keys, and implementing concurrency with PostgreSQL transactions and an appropriately scoped connection pool. Validate round-trip precision, ordering, and conflict behavior before cutover.

SQLite v5 binds source locations and their local review records to exact v4 extraction pages. The migration adds two tables and an index. The v4 baseline remains usable for financial workflows and native extraction. [V5 migration, backup and independent restore rehearsal](phase-2.1C-document-structure.md#migration-and-rollback)
