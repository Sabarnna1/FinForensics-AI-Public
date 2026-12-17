# Phase 2.1A document registry and originals

Phase 2.1A adds a **Documents** tab for saved cases. Confirm the legal issuer, stage an original PDF and review its filing identity before registration. The tab shows the filing history, SHA-256, publication evidence and operative version for a selected date. Every registered version starts with extraction pending.

## Current high-level design

The registry implements the intake portion of consolidation decisions ADR-02 through ADR-04 and gates G-DOC and G-RESTORE. Phase 2.1A places issuer documents in D3. The financial brief continues to consume its existing D1 conclusions and financial evidence. Future extraction and retrieval must carry their own validation and release evidence.

```mermaid
flowchart LR
  Browser[Next.js saved case] --> API[Loopback FastAPI]
  API --> Financial[Existing workbook and financial workflows]
  Financial --> SQLite[(SQLite financials and reports)]
  API --> Registry[Scoped document registry]
  Registry --> SQLite
  Registry --> Staged[Private staged bytes]
  Staged --> Worker[Bounded pypdf worker]
  Worker -->|Structural result and page count| Registry
  Registry --> Originals[Private SHA-256 originals]
  Registry -. future extraction job .-> Extraction[Phase 2.1B]
```

An annual report goes through a staging step much like a reviewed ETL load. The API copies small blocks of the uploaded file, hashes the exact bytes and asks a separate process to check the PDF structure. The analyst confirms the case's legal entity and filing details. SQLite records the reviewed filing version and evidence of publication. The original is installed under its hash in private local storage. Adding a revised filing records another version, and its source dates determine when it becomes operative.

## Registry low-level design

```mermaid
erDiagram
  DOCUMENT_WORKSPACES ||--o{ DOCUMENT_ISSUERS : owns
  COMPANIES ||--o| DOCUMENT_CASE_ISSUERS : binds
  DOCUMENT_ISSUERS ||--o{ DOCUMENT_CASE_ISSUERS : identifies
  DOCUMENT_CASE_ISSUERS ||--o{ DOCUMENT_UPLOADS : stages
  DOCUMENT_ISSUERS ||--o{ DOCUMENT_BLOBS : controls
  DOCUMENT_ISSUERS ||--o{ FILING_SERIES : files
  FILING_SERIES ||--|{ FILING_VERSIONS : contains
  DOCUMENT_BLOBS ||--o{ FILING_VERSIONS : supplies
  FILING_VERSIONS ||--|{ FILING_SCOPE_REVIEWS : records
  FILING_VERSIONS ||--|{ PUBLICATION_EVENTS : dates
  FILING_VERSIONS |o--o| FILING_VERSIONS : supersedes
  PUBLICATION_EVENTS |o--o| PUBLICATION_EVENTS : corrects
```

| Table | Key and data |
| --- | --- |
| `document_workspaces` | Singleton `local` workspace. This edition shares the local operator's authorization boundary. |
| `document_issuers` | Workspace and opaque ID. Confirmed legal name remains distinct from a financial case label or stock symbol. |
| `document_case_issuers` | Workspace and saved case ID. The case links by FK to `companies` and by composite FK to a reviewed issuer. An IPO and a Listed case may explicitly link to the same issuer. |
| `document_uploads` | Opaque upload ID scoped to a saved case. Original display name, byte count, page count, hash, upload time and expiry. Files remain in staging across a backend restart until confirmed, discarded or expired. |
| `document_blobs` | Workspace and SHA-256. Includes issuer, size, page count and purge time. Composite reference keys bind the issuer to every use of the bytes. |
| `filing_series` | Workspace, issuer and opaque series ID. An issuer-reviewed label and type identify a series. Normalized labels are unique per issuer and type. |
| `filing_versions` | Workspace, issuer, series and version number. Original, revised, restated and corrigendum each have immutable content identity and registration metadata. A superseding version references the immediately preceding version in the same series. The version stores its metadata contract as `1`. |
| `filing_scope_reviews` | Exact version and review number. Append-only fiscal dates, reporting basis, currency and review time. A reporting correction preserves the previous review and publication history. |
| `publication_events` | Stable local event ID and unique workspace, channel and receipt hash. A publication, withdrawal or reinstatement records three independent dates, verification status, source and local recording time. Corrections retain earlier entries. Reinstatement references a withdrawal of the same version. |

The registry accepts annual reports, financial statements, DRHPs, RHPs, final prospectuses and exchange filings in PDF form. Keep a prospectus's optional fiscal fields blank when a single interval or basis cannot describe the filing. For annual reports and financial statements, a different verified closing date requires a distinct series. A new filename never creates a new content identity. Exact bytes are shared across distinct filings for the same confirmed issuer. Exact active duplicates within one series are rejected. The initial issuer binding prevents an accidental association of those bytes with a different issuer.

The calendar-date policy `filing-calendar-date-v1` requires an attributable publication source and reviewed first-public-availability and operative dates. Both must be on or before the selected cutoff. The disclosed publication date stays available as a separate fact. Upload and registration times are local custody timestamps. Unknown clocks or conflicting chronology withhold operative selection. A newer operative version remains the selected version even while extraction is pending. Withdrawal removes that version from eligibility and reinstatement restores the same version and original. A revoked version stays visible as a lineage record. Sub-day publication order and legal adjudication of source conflicts require a later phase.

## Upload and transaction boundaries

```mermaid
sequenceDiagram
  participant Analyst as Analyst in Documents
  participant API as FastAPI
  participant Stage as Private staged file
  participant Probe as Isolated PDF worker
  participant DB as SQLite registry
  participant Blob as Private original storage
  Analyst->>API: Multipart upload for a reviewed issuer
  API->>Stage: Bounded copy and SHA-256
  API->>Probe: Verify catalog and page tree
  Probe-->>API: Safe result and page count
  API->>DB: Record case-scoped staging receipt
  API-->>Analyst: Preview and duplicate information
  Analyst->>API: Confirm filing identity and metadata
  API->>DB: Begin immediate and recheck scope and lineage
  API->>Blob: Verify exact bytes and install atomically
  API->>DB: Commit version, scope, event and stage consumption
  API->>Stage: Remove staged copy after commit
  API-->>Analyst: Registered, extraction pending
```

- `backend/document_routes.py` handles loopback scope, bounded multipart parsing, API errors and downloads. `backend/document_store.py` reads and writes the registry and manages the file/SQLite boundary. `backend/document_timeline.py` evaluates the publication ledger. `backend/document_storage.py` owns file paths and hashing. `backend/pdf_structure.py` runs in the restricted worker. `app/documents.tsx` provides the saved-case flow.
- The database path determines its own `<database filename>.documents` sibling directory. `staging/<upload-id>.part` and `originals/<sha256>.pdf` use application identifiers. An installation temporary sits beside its final file. The worker keeps PDF content streams out of the ingestion flow and reports a bounded structural result. The parser is pypdf 7.2.0 with strict parsing, signature and EOF checks, encryption denial and page-tree validation. [Pinned parser API](https://pypdf.readthedocs.io/en/7.2.0/modules/PdfReader.html)
- Two uploads per backend process may receive or validate concurrently. The default file limit is 24 MiB, the default page limit is 1,000 and the stage expiry is 30 minutes. Configuration can lower the byte limit, set up to 2,000 pages and set expiry between one and 120 minutes. A single multipart file is accepted with a 16 KiB envelope allowance and a 60-second receive deadline. Multipart spooling starts after 1 MiB. The registry holds at most 12 pending stages. `FINFORENSICS_PDF_MAX_BYTES`, `FINFORENSICS_PDF_MAX_PAGES` and `FINFORENSICS_PDF_STAGE_TTL_SECONDS` are documented in `.env.example`.
- The worker gets a 12-second wall deadline, an 8-second user CPU limit and a 256 MiB memory limit. Windows uses a Job Object. Linux uses resource limits. A worker that cannot establish its resource guard fails closed. The worker has the local OS account's permissions and a minimal environment, with no provider settings. The caps constrain resource use and the attachment policy prevents inline serving. Structural acceptance provides no malware certification. [Windows job resource limits](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information)
- Registration installs a verified original before the SQLite transaction commits metadata. The staged file survives a rollback. An installed original with no committed reference is an orphan eligible for local cleanup. The Windows move requests write-through. The Unix path flushes the containing directory. Ordinary financial and AI endpoints never parse PDFs or inspect document directories. [Windows write-through move](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw)
- Deletion commits the local tombstone first and removes the display filename and publication receipt/source text from application records. When the last active reference is revoked, physical cleanup is attempted under a fresh writer reservation. Other authorized active references keep their shared bytes. A blocked unlink leaves cleanup pending. Normally staged files expire automatically. The explicit cleanup endpoint also removes interrupted-install files, unreferenced originals and old abandoned staging files. Backups, independent workbook sources, open downloads and SQLite or filesystem remnants follow their own retention policy. Deletion establishes application revocation and best-effort file removal.
- Downloads use an attachment with `nosniff`, `no-store` and a safe encoded display name. The backend verifies the stored length and SHA-256 before serving bytes. If a referenced original is missing or damaged, restore its exact bytes from a trusted paired backup while the API is stopped. Restore the complete DB and originals snapshot to a disposable location first and verify downloads there. A valid-looking replacement is a different original unless its hash matches.

Keep FastAPI bound to loopback and the documents directory private to the OS operator. The document handlers enforce a loopback peer in addition to the existing Host and browser write-origin checks. Restrict the storage folder with its inherited Windows ACL or the local service user's permissions. PDF JavaScript, attachments and other embedded actions remain inert in the registry. Opening a manually downloaded PDF transfers it to the chosen viewer and its security policy. Shared-server authentication, multi-tenant authorization, separate sandbox credentials, total workspace disk quotas, signed source verification and secure erasure require further engineering.

## API and frontend

Every route starts with `/api/cases/{case_id}/documents`. A saved case determines the issuer scope. `series_id`, upload ID and version are validated without exposing local paths.

| Route after prefix | Operation |
| --- | --- |
| `GET /` | Get the confirmed issuer and a page of filings using `limit` and `after`. The implemented root path omits the trailing slash. |
| `POST /issuer` | Review a new legal issuer or explicitly link an existing saved case's issuer. |
| `POST /stage`, `DELETE /stage/{upload_id}` | Stage one PDF or discard that case's pending bytes. |
| `POST /register` | Confirm a new series or a specific latest-version replacement. |
| `GET /{series_id}/versions`, `GET /{series_id}/versions/{version}` | Inspect version history, reporting metadata reviews and publication events. |
| `POST /{series_id}/versions/{version}/scope` | Append a reviewed reporting-metadata correction. |
| `POST /{series_id}/versions/{version}/events` | Append publication evidence, correction, withdrawal or reinstatement. |
| `GET /{series_id}/operative?as_of=YYYY-MM-DD` | Evaluate availability independently of processing. |
| `GET /{series_id}/versions/{version}/original` | Download an authorized, verified original as an attachment. |
| `DELETE /{series_id}/versions/{version}` | Revoke access and report the physical cleanup result. |
| `POST /cleanup` | Reconcile abandoned files and retry local cleanup. |

The PDF flow works with providers disabled. The financial ledger, candidate registry and saved reports have no document dependencies at this phase. Approved future evidence must retain exact issuer, filing/version, content hash, verified cutoff and source location before joining the financial evidence projection. [Current AI walkthrough supplement](phase-2.0-llm.md#phase-21a-document-boundary)

## Windows CMD walkthrough on a new database

Start from the repository root in both CMD windows. Use a new filename that has never held saved data.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "FINFORENSICS_DB=data\phase21a-manual.sqlite3"
set "LLM_ENABLED=false"
set "PYTHON_DOTENV_DISABLED=1"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "NEXT_PUBLIC_API_URL=http://127.0.0.1:8000"
npm run dev -- --hostname 127.0.0.1 --port 3000
```

1. Open `http://127.0.0.1:3000`. Save a financial case using permissioned local financial inputs, and choose **My cases** and that case.
2. Open **Documents** and confirm the legal issuer. Use **Stage PDF** on an authorized original. Inspect the page count and size. Confirm the filing type, label and known source metadata, then choose **Register PDF**.
3. Inspect the filing and download the original. Stage the same file under a different filename and check the duplicate message, then discard the new stage.
4. In the filing detail, choose **Register new version** and use a distinct authorized revision. Select dates before and after its documented release. Inspect each version independently.
5. Use **Record publication action or correction** for a verified withdrawal or reinstatement. Test **Delete version** on disposable data. The version remains in history with its download link removed.

## Future owner-authorized migration and rollback

The saved database was upgraded to v3 after owner authorization. Fresh databases start at v3. Existing v1 and v2 databases keep their existing financial workloads on startup. Document routes return `document_migration_required` until v3 is applied. This migration adds nine registry tables and preserves the financial and report tables. A v1 database first needs the explicit report migration.

After owner authorization, stop FastAPI, Next.js and any SQLite clients. Confirm the database path and inspect the schema before upgrading. The command uses a writer reservation and SQLite's backup API, including committed WAL pages. It verifies foreign keys and integrity, records the backup, and leaves the verified backup beside the database. Retain the printed absolute backup path. A second run verifies the existing v3 state.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
if not exist "data\finforensics.sqlite3" exit /b 1
dir "data\finforensics.sqlite3"
.venv\Scripts\python.exe -m backend.database migrate "data\finforensics.sqlite3"
.venv\Scripts\python.exe -m scripts.migrate_documents --database "data\finforensics.sqlite3"
.venv\Scripts\python.exe -m backend.database migrate "data\finforensics.sqlite3"
```

Independently restore and verify the backup before starting against the upgraded database. Set `PRE_V3_BACKUP` to the exact path printed by the migration. Confirm that the disposable restore shows v2, SQLite integrity `ok` and the pre-migration financial counts, and that the upgraded file shows v3 with the same counts. Keep the backup and logs private.

```cmd
set "PRE_V3_BACKUP=E:\AI-Projects\FinForensics-AI\data\NAME-PRINTED-BY-MIGRATION.sqlite3"
.venv\Scripts\python.exe -m backend.database backup "%PRE_V3_BACKUP%" "data\phase21a-pre-v3-verify.sqlite3"
.venv\Scripts\python.exe -m backend.database migrate "data\phase21a-pre-v3-verify.sqlite3"
```

For rollback, stop clients and preserve the upgraded file and its sidecars. Restore to a separate filename. Start against the restored file only after confirming v2, full integrity and the expected counts. This preserves both the failed or superseded database and its backup.

```cmd
.venv\Scripts\python.exe -m backend.database backup "%PRE_V3_BACKUP%" "data\finforensics-restored-v2.sqlite3"
.venv\Scripts\python.exe -m backend.database migrate "data\finforensics-restored-v2.sqlite3"
set "FINFORENSICS_DB=data\finforensics-restored-v2.sqlite3"
set "LLM_ENABLED=false"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

A v2 backup has no document records. Preserve an upgraded document root with its database if returning to v3 later. Once v3 holds active documents, perform a coordinated offline backup of a consistent SQLite snapshot and its exact `originals` directory. For a restored database with a different filename, restore the originals under its derived `<restored filename>.documents/originals` location. Verify exact hashes and original access before cutover. Keep all backups and receipts local and Git-ignored.

## Verification and Phase 2.1B handoff

The saved-database rehearsal used a disposable byte-identical v2 copy captured with no live sidecars. Migration, idempotent rerun, independent restoration and application startup passed. Two companies, 92 statements, 46 revisions, zero digit samples and zero saved AI reports were preserved. All four deterministic series and the exact financial table fingerprints matched. `integrity_check` returned `ok` and `foreign_key_check` found zero violations. A separate synthetic WAL test preserved an existing cited mock report through migration and injected-DDL rollback.

### Original-file timings

Windows, Python 3.13.9, SQLite 3.54.1 and pypdf 7.2.0. Each document used five timed uploads and registrations after one warm-up. The structural worker starts fresh on every upload. Listing and detail each used 25 measurements. Figures below are median milliseconds. Upload includes local multipart staging, flush, the isolated worker and preview. Hash/copy and worker time are measured substeps. File sizes and registered page counts come from the actual preview. The document measurements predate the final route-order and UI fixes and apply to the measured build. The structural parser, stage hashing and original storage paths use the same implementation. Peak memory was not measured.

| Original | Bytes | Pages | Upload | Hash/copy | Worker | Register | Duplicate stage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Synthetic blank PDF | 429 | 1 | 395.45 | 0.04 | 369.80 | 40.10 | 451.33 |
| Permissioned annual report | 12,871,871 | 128 | 482.67 | 24.25 | 369.95 | 57.64 | 598.33 |
| Permissioned RHP | 8,679,204 | 301 | 684.82 | 19.68 | 603.87 | 64.10 | 758.00 |
| Permissioned final prospectus | 8,032,024 | 295 | 835.13 | 18.59 | 732.60 | 69.01 | 819.00 |

Listing medians were 10.78–16.37 ms and listing p95 was 22.90–31.50 ms. Detail medians were 9.63–15.14 ms and detail p95 was 24.20–28.21 ms. The capped upload sample supports a median, with too few measurements for a stable upload p95. The synthetic fixture and permissioned originals are timed under disposable issuer metadata. Use `python -m scripts.benchmark_document_registry --pdf PATH` for a local original you may use, or omit `--pdf` for the synthetic benchmark alone. Timings contain no original paths or extracted document content.

### Matched financial timing

The benchmark reused the B.2 synthetic workloads, the same 127,575 workbook bytes and the same mock inference settings. Early sequential runs showed order-dependent workbook and calculation variance. A cold-start check also exposed lazy document-router resolution before the financial routes. Registration of the document router now follows the existing routes. The final comparison pinned both branch workers to one logical CPU on the i5-12450H and alternated the first worker each pair. It used the same Python and SQLite runtimes. Numbers below are milliseconds, with n per branch. The warm runs used primed application caches and cold rows opened a fresh application against the same disposable data. The warm cache event counts and evidence-budget projections matched in the complete matched workload.

| Operation | n | B.2 median | 2.1A median | B.2 p95 | 2.1A p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Warm company list | 24 | 4.78 | 5.04 | 6.01 | 6.23 |
| Warm company detail | 24 | 4.41 | 4.56 | 5.64 | 5.90 |
| Warm historical range | 24 | 6.33 | 6.40 | 7.75 | 8.64 |
| Warm saved report | 24 | 21.17 | 22.73 | 29.20 | 31.29 |
| Evidence and candidate budget | 24 | 25.22 | 23.76 | 32.98 | 32.55 |
| Cold company list | 8 | 20.12 | 22.67 | — | — |
| Cold company detail | 8 | 371.88 | 338.09 | — | — |
| Workbook preview | 10 | 520.17 | 509.73 | — | — |
| Workbook confirmation | 10 | 21.92 | 22.21 | — | — |

These local measurements show small changes in warm financial requests and mixed changes in cold starts. The paired measurement did not reproduce the large workbook slowdown seen in one sequential run. Keep the existing cache and route boundaries and remeasure with the extractor disabled before admitting any Phase 2.1B background workload.

The B.2 checkpoint was `4a7179d8e7883d70798e1c3c17d3ebd7d806cdc3`. The 27-file review covered direct comparable receivables and operating revenue, positive priors, source-cell reconciliation, legacy REC scoring, exports, candidate citations and report compatibility. Sixty-seven focused local tests passed. Both private CI jobs passed. The backend job reported 257 passed and nine skips. [Checkpoint CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/47877218988)

### Executed acceptance checks

- The recovered targeted run passed 26 checks, including 25 registry checks and the existing OpenAPI snapshot test. The resumed full Python run passed 291. The isolated clean-source run passed 282 with nine expected skips for private reference fixtures. The existing Starlette `TestClient` deprecation warning remains.
- OpenAPI generation and drift checks, frontend type generation and TypeScript, the production build and dependency checks passed. All B.2 API paths and model contracts matched the checkpoint. Twelve document paths were added. The Node dependency listing recorded two extraneous optional packages in the existing local installation.
- Headless Chrome 158 passed the financial and document workflows on desktop and at 390 px. It verified metadata review, malformed upload feedback, duplicate staging, original bytes, as-of versions and removal of the download link after revocation. The first resumed attempt timed out during local API startup. The retry used the absolute virtual-environment interpreter and exited successfully.
- The CLI rehearsal on the disposable saved-data copy produced a readable pre-v3 backup. Repeating the command left schema v3 in place, and independent restoration verified schema v2 with matching financial records. The injected rollback test preserved an existing mock report and its citations.
- The pre-authorization audit confirmed schema v2, SQLite integrity `ok`, zero foreign-key violations and all 311 protected fingerprint matches. The tests used no hosted inference.

### Saved database and owner acceptance

On 8 December 2026, the authorized v2-to-v3 migration ran after a WAL-aware backup was independently restored and verified. The migration also produced its own pre-v3 backup, which restored independently to v2. The upgraded database had all nine registry tables and one local workspace row. The other registry tables were empty. A second migration invocation verified v3 without creating another backup.

Counts and ordered payload fingerprints matched for two companies, 92 financial statements and 46 revisions. All four deterministic reporting series matched. SQLite reported integrity `ok` and zero foreign-key violations. Report and lease tables were empty before and after, so this saved-data check had no existing citations to compare. The disposable regression covered a cited mock report. Backup paths and full fingerprints are in the ignored local receipt.

FastAPI and the production frontend started against the saved v3 database with hosted inference disabled. Read-only API checks covered two companies, four financial histories, report history and the empty document registry. Chrome showed the saved dashboard, Year-wise review, empty report history and the issuer confirmation screen for both cases. The migration and application smoke tests created no saved documents or reports.

The owner reported manual acceptance using a genuine Adani Enterprises FY2025 annual report of 17.3 MiB and 609 pages. Financial statement persistence, PDF registration, document inspection, original-file download and duplicate recognition worked. The owner also exercised document deletion. The owner observed registration taking approximately one second. This was a manual observation. The controlled benchmark and its workloads are recorded separately above.

Phase 2.1B can take a specific, authorized filing version and hash as its extraction input. It must add extraction-generation identity, per-page statuses, physical page locators, provenance, quality checks and restartable processing. Strict investigations must resolve the operative filing first and abstain when that exact version lacks valid evidence. Genuine DRHP and financial-statement document cases, broader PDF layouts and representative hosted Groq acceptance remain separate release evidence.
