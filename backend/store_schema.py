"""Versioned SQLite schema, connection settings and verified backup primitives."""

from contextlib import closing
from pathlib import Path

import pysqlite3 as sqlite


REPORT_VERSION = 2
DOCUMENT_VERSION = 3
EXTRACTION_VERSION = 4
STRUCTURE_VERSION = 5
CHUNK_VERSION = 6
EMBEDDING_VERSION = 7
INTEGRATED_VERSION = 8
VERSION = INTEGRATED_VERSION
BUSY_TIMEOUT_MS = 10_000

SCHEMA = (
    """CREATE TABLE companies (
        id TEXT NOT NULL PRIMARY KEY,
        company TEXT NOT NULL,
        symbol TEXT NOT NULL,
        universe TEXT NOT NULL CHECK (universe IN ('Listed', 'IPO')),
        sector TEXT NOT NULL,
        company_type TEXT NOT NULL CHECK (company_type IN (
            'unclassified', 'public_manufacturing', 'nonfinancial_nonmanufacturing', 'financial')),
        altman_variant TEXT CHECK (altman_variant IN ('fal', 'original', 'nonmanufacturing')),
        CHECK (id = universe || ':' || symbol)
    ) WITHOUT ROWID""",
    """CREATE TABLE financial_statements (
        case_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        basis TEXT NOT NULL CHECK (basis IN ('Standalone', 'Consolidated')),
        currency TEXT NOT NULL CHECK (currency GLOB '[A-Z][A-Z][A-Z]'),
        fiscal_year INTEGER NOT NULL CHECK (fiscal_year BETWEEN 1900 AND 2199),
        end_month INTEGER CHECK (end_month BETWEEN 1 AND 12),
        position INTEGER NOT NULL CHECK (position >= 0),
        payload TEXT NOT NULL CHECK (json_valid(payload) AND json_type(payload) = 'object'),
        observations TEXT NOT NULL CHECK (json_valid(observations) AND json_type(observations) = 'array'),
        PRIMARY KEY (case_id, basis, currency, fiscal_year)
    ) WITHOUT ROWID""",
    """CREATE TABLE digit_samples (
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
    )""",
    """CREATE UNIQUE INDEX digit_samples_annual
        ON digit_samples(case_id, basis, currency, fiscal_year) WHERE fiscal_year IS NOT NULL""",
    """CREATE UNIQUE INDEX digit_samples_unassigned ON digit_samples(case_id) WHERE fiscal_year IS NULL""",
    """CREATE TABLE period_revisions (
        id INTEGER PRIMARY KEY,
        case_id TEXT NOT NULL REFERENCES companies(id) ON DELETE RESTRICT,
        basis TEXT NOT NULL CHECK (basis IN ('Standalone', 'Consolidated')),
        currency TEXT NOT NULL CHECK (currency GLOB '[A-Z][A-Z][A-Z]'),
        fiscal_year INTEGER NOT NULL CHECK (fiscal_year BETWEEN 1900 AND 2199),
        archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        payload TEXT NOT NULL CHECK (json_valid(payload) AND json_type(payload) = 'object')
    )""",
    """CREATE INDEX period_revisions_scope
        ON period_revisions(case_id, basis, currency, fiscal_year, id)""",
    """CREATE TABLE schema_migrations (
        version INTEGER PRIMARY KEY,
        description TEXT NOT NULL,
        applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        backup_file TEXT
    )""",
)

TABLES = {"companies", "financial_statements", "digit_samples", "period_revisions", "schema_migrations"}
REPORT_TABLES = {"ai_reports", "ai_report_leases"}

REPORT_SCHEMA = (
    """CREATE TABLE ai_reports (
        id INTEGER PRIMARY KEY,
        case_id TEXT NOT NULL,
        synthetic INTEGER NOT NULL CHECK (synthetic IN (0, 1)),
        saved_case_id TEXT GENERATED ALWAYS AS (CASE WHEN synthetic = 0 THEN case_id END)
            REFERENCES companies(id) ON DELETE RESTRICT,
        series TEXT NOT NULL,
        start_year INTEGER NOT NULL CHECK (start_year BETWEEN 1900 AND 2199),
        end_year INTEGER NOT NULL CHECK (end_year BETWEEN start_year AND 2199),
        mode TEXT NOT NULL CHECK (mode IN ('hosted', 'mock', 'deterministic')),
        stream_key TEXT NOT NULL CHECK (length(stream_key) = 64),
        reuse_key TEXT NOT NULL CHECK (length(reuse_key) = 64),
        version INTEGER NOT NULL CHECK (version >= 1),
        previous_report_id INTEGER CHECK (previous_report_id < id),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        deleted_at TEXT,
        review_status TEXT NOT NULL DEFAULT 'unreviewed' CHECK (review_status = 'unreviewed'),
        validation_status TEXT NOT NULL DEFAULT 'validated' CHECK (validation_status IN ('validated', 'withheld')),
        metadata TEXT NOT NULL CHECK (json_valid(metadata) AND json_type(metadata) = 'object'),
        payload TEXT,
        payload_hash TEXT,
        CHECK ((version = 1) = (previous_report_id IS NULL)),
        CHECK ((validation_status = 'validated' AND deleted_at IS NULL AND payload IS NOT NULL
                AND json_valid(payload) AND json_type(payload) = 'object'
                AND payload_hash IS NOT NULL AND length(payload_hash) = 64)
            OR (validation_status = 'withheld' AND deleted_at IS NOT NULL AND payload IS NULL AND payload_hash IS NULL)),
        UNIQUE (id, stream_key),
        UNIQUE (stream_key, version),
        FOREIGN KEY (previous_report_id, stream_key) REFERENCES ai_reports(id, stream_key)
    )""",
    """CREATE INDEX ai_reports_history
        ON ai_reports(case_id, synthetic, series, start_year, end_year, id DESC)""",
    """CREATE INDEX ai_reports_reuse ON ai_reports(stream_key, reuse_key, id DESC)""",
    """CREATE TABLE ai_report_leases (
        stream_key TEXT PRIMARY KEY NOT NULL,
        token TEXT NOT NULL,
        expires_at INTEGER NOT NULL
    ) WITHOUT ROWID""",
)

DOCUMENT_TABLES = {
    "document_workspaces", "document_issuers", "document_case_issuers", "document_blobs",
    "filing_series", "filing_versions", "filing_scope_reviews", "publication_events", "document_uploads",
}

DOCUMENT_SCHEMA = (
    """CREATE TABLE document_workspaces (
        workspace TEXT PRIMARY KEY CHECK (workspace = 'local')
    ) WITHOUT ROWID""",
    "INSERT INTO document_workspaces VALUES ('local')",
    """CREATE TABLE document_issuers (
        workspace TEXT NOT NULL REFERENCES document_workspaces(workspace),
        issuer_id TEXT NOT NULL,
        legal_name TEXT NOT NULL,
        PRIMARY KEY (workspace, issuer_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE document_case_issuers (
        workspace TEXT NOT NULL,
        case_id TEXT NOT NULL REFERENCES companies(id) ON DELETE RESTRICT,
        issuer_id TEXT NOT NULL,
        PRIMARY KEY (workspace, case_id),
        FOREIGN KEY (workspace, issuer_id) REFERENCES document_issuers(workspace, issuer_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE document_blobs (
        workspace TEXT NOT NULL,
        sha256 TEXT NOT NULL CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
        issuer_id TEXT NOT NULL,
        byte_count INTEGER NOT NULL CHECK (byte_count > 0),
        page_count INTEGER NOT NULL CHECK (page_count > 0),
        purged_at TEXT,
        PRIMARY KEY (workspace, sha256),
        UNIQUE (workspace, issuer_id, sha256),
        FOREIGN KEY (workspace, issuer_id) REFERENCES document_issuers(workspace, issuer_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE filing_series (
        workspace TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        series_id TEXT NOT NULL,
        document_type TEXT NOT NULL CHECK (document_type IN
            ('annual_report', 'drhp', 'rhp', 'prospectus', 'financial_statement', 'exchange_filing')),
        label TEXT NOT NULL,
        label_key TEXT NOT NULL,
        PRIMARY KEY (workspace, issuer_id, series_id),
        UNIQUE (workspace, issuer_id, document_type, label_key),
        FOREIGN KEY (workspace, issuer_id) REFERENCES document_issuers(workspace, issuer_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE filing_versions (
        workspace TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        series_id TEXT NOT NULL,
        version INTEGER NOT NULL CHECK (version >= 1),
        supersedes INTEGER,
        version_kind TEXT NOT NULL CHECK (version_kind IN ('original', 'revised', 'restated', 'corrigendum')),
        sha256 TEXT NOT NULL,
        display_filename TEXT,
        uploaded_at TEXT NOT NULL,
        registered_at TEXT NOT NULL,
        deleted_at TEXT,
        metadata_version INTEGER NOT NULL DEFAULT 1 CHECK (metadata_version = 1),
        CHECK ((version = 1 AND supersedes IS NULL AND version_kind = 'original')
            OR (version > 1 AND supersedes IS NOT NULL AND supersedes = version - 1 AND version_kind <> 'original')),
        CHECK ((display_filename IS NULL) = (deleted_at IS NOT NULL)),
        PRIMARY KEY (workspace, issuer_id, series_id, version),
        FOREIGN KEY (workspace, issuer_id, series_id) REFERENCES filing_series(workspace, issuer_id, series_id),
        FOREIGN KEY (workspace, issuer_id, series_id, supersedes)
            REFERENCES filing_versions(workspace, issuer_id, series_id, version),
        FOREIGN KEY (workspace, issuer_id, sha256) REFERENCES document_blobs(workspace, issuer_id, sha256)
    ) WITHOUT ROWID""",
    """CREATE UNIQUE INDEX filing_active_content ON filing_versions(workspace, issuer_id, series_id, sha256)
        WHERE deleted_at IS NULL""",
    """CREATE INDEX filing_content_references ON filing_versions(workspace, issuer_id, sha256)
        WHERE deleted_at IS NULL""",
    """CREATE TABLE filing_scope_reviews (
        workspace TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        series_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        review INTEGER NOT NULL CHECK (review >= 1),
        reviewed_at TEXT NOT NULL,
        fiscal_start TEXT,
        fiscal_end TEXT,
        reporting_basis TEXT CHECK (reporting_basis IN ('Standalone', 'Consolidated', 'Both')),
        currency TEXT CHECK (currency GLOB '[A-Z][A-Z][A-Z]'),
        CHECK (fiscal_start IS NULL OR fiscal_end IS NULL OR fiscal_start <= fiscal_end),
        PRIMARY KEY (workspace, issuer_id, series_id, version, review),
        FOREIGN KEY (workspace, issuer_id, series_id, version)
            REFERENCES filing_versions(workspace, issuer_id, series_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE publication_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        workspace TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        series_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        action TEXT NOT NULL CHECK (action IN ('publish', 'withdraw', 'reinstate')),
        channel TEXT NOT NULL,
        receipt_hash TEXT NOT NULL CHECK (length(receipt_hash) = 64),
        receipt TEXT,
        source TEXT,
        publication_date TEXT,
        available_on TEXT,
        effective_on TEXT,
        reviewed INTEGER NOT NULL CHECK (reviewed IN (0, 1)),
        recorded_at TEXT NOT NULL,
        corrects_event INTEGER UNIQUE CHECK (corrects_event < event_id),
        withdrawal_event INTEGER CHECK (withdrawal_event < event_id),
        CHECK ((action = 'reinstate') = (withdrawal_event IS NOT NULL)),
        CHECK (reviewed = 0 OR (available_on IS NOT NULL AND effective_on IS NOT NULL)),
        UNIQUE (workspace, channel, receipt_hash),
        UNIQUE (workspace, issuer_id, series_id, version, event_id),
        FOREIGN KEY (workspace, issuer_id, series_id, version)
            REFERENCES filing_versions(workspace, issuer_id, series_id, version),
        FOREIGN KEY (workspace, issuer_id, series_id, version, corrects_event)
            REFERENCES publication_events(workspace, issuer_id, series_id, version, event_id),
        FOREIGN KEY (workspace, issuer_id, series_id, version, withdrawal_event)
            REFERENCES publication_events(workspace, issuer_id, series_id, version, event_id)
    )""",
    """CREATE TABLE document_uploads (
        upload_id TEXT NOT NULL PRIMARY KEY,
        workspace TEXT NOT NULL,
        case_id TEXT NOT NULL,
        sha256 TEXT NOT NULL CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
        byte_count INTEGER NOT NULL CHECK (byte_count > 0),
        page_count INTEGER NOT NULL CHECK (page_count > 0),
        display_filename TEXT NOT NULL,
        uploaded_at TEXT NOT NULL,
        expires_at INTEGER NOT NULL,
        FOREIGN KEY (workspace, case_id) REFERENCES document_case_issuers(workspace, case_id)
    ) WITHOUT ROWID""",
    "CREATE INDEX document_upload_expiry ON document_uploads(workspace, expires_at)",
)


EXTRACTION_TABLES = {"document_extractions", "document_extraction_pages"}
EXTRACTION_SCHEMA = (
    """CREATE UNIQUE INDEX filing_version_source
        ON filing_versions(workspace, issuer_id, series_id, version, sha256)""",
    """CREATE TABLE document_extractions (
        id TEXT PRIMARY KEY,
        workspace TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        series_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        engine_version TEXT NOT NULL,
        config_hash TEXT NOT NULL,
        config_json TEXT NOT NULL CHECK (json_valid(config_json)),
        state TEXT NOT NULL CHECK (state IN ('queued','running','completed','failed','cancelled')),
        active INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0,1) AND (active=0 OR state='completed')),
        page_count INTEGER NOT NULL CHECK (page_count > 0),
        processed INTEGER NOT NULL DEFAULT 0 CHECK (processed BETWEEN 0 AND page_count),
        text_pages INTEGER NOT NULL DEFAULT 0,
        review_pages INTEGER NOT NULL DEFAULT 0,
        scan_pages INTEGER NOT NULL DEFAULT 0,
        empty_pages INTEGER NOT NULL DEFAULT 0,
        failed_pages INTEGER NOT NULL DEFAULT 0,
        text_bytes INTEGER NOT NULL DEFAULT 0,
        warnings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
        created_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        last_activated_at TEXT,
        lease_until INTEGER,
        error_code TEXT,
        manifest_sha256 TEXT CHECK (manifest_sha256 IS NULL OR length(manifest_sha256)=64),
        CHECK (state <> 'completed' OR manifest_sha256 IS NOT NULL),
        FOREIGN KEY (workspace, issuer_id, series_id, version, sha256)
            REFERENCES filing_versions(workspace, issuer_id, series_id, version, sha256)
    ) WITHOUT ROWID""",
    """CREATE INDEX extraction_filing_history
        ON document_extractions(workspace, issuer_id, series_id, version, created_at DESC, id DESC)""",
    """CREATE UNIQUE INDEX extraction_inflight
        ON document_extractions(workspace, issuer_id, series_id, version) WHERE state IN ('queued','running')""",
    """CREATE UNIQUE INDEX extraction_running ON document_extractions(state) WHERE state='running'""",
    """CREATE UNIQUE INDEX extraction_active
        ON document_extractions(workspace, issuer_id, series_id, version) WHERE active=1""",
    """CREATE INDEX extraction_queue ON document_extractions(state, created_at, id) WHERE state='queued'""",
    """CREATE TABLE document_extraction_pages (
        generation_id TEXT NOT NULL REFERENCES document_extractions(id) ON DELETE CASCADE,
        page_index INTEGER NOT NULL CHECK (page_index >= 0),
        pdf_label TEXT,
        status TEXT NOT NULL CHECK (status IN ('native','needs_review','suspected_scan','empty','failed')),
        text TEXT NOT NULL,
        content_sha256 TEXT NOT NULL,
        char_count INTEGER NOT NULL,
        warnings TEXT NOT NULL CHECK (json_valid(warnings)),
        processed_at TEXT NOT NULL,
        elapsed_ms INTEGER NOT NULL,
        PRIMARY KEY (generation_id,page_index)
    ) WITHOUT ROWID""",
)


STRUCTURE_TABLES = {"document_structures", "document_structure_items"}
STRUCTURE_SCHEMA = (
    """CREATE TABLE document_structures (
        generation_id TEXT PRIMARY KEY REFERENCES document_extractions(id) ON DELETE CASCADE,
        binding TEXT NOT NULL CHECK(length(binding)=64),
        method TEXT NOT NULL, created_at TEXT NOT NULL,
        item_count INTEGER NOT NULL CHECK(item_count BETWEEN 0 AND 6000),
        warnings TEXT NOT NULL CHECK(json_valid(warnings))
    ) WITHOUT ROWID""",
    """CREATE TABLE document_structure_items (
        generation_id TEXT NOT NULL REFERENCES document_structures(generation_id) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL CHECK(ordinal >= 1),
        page_index INTEGER NOT NULL,
        payload TEXT NOT NULL CHECK(json_valid(payload)),
        reviewed_at TEXT, rationale TEXT,
        CHECK((reviewed_at IS NULL) = (rationale IS NULL)),
        PRIMARY KEY(generation_id,ordinal),
        FOREIGN KEY(generation_id,page_index) REFERENCES document_extraction_pages(generation_id,page_index) ON DELETE CASCADE
    ) WITHOUT ROWID""",
    """CREATE INDEX structure_by_page ON document_structure_items(generation_id,page_index,ordinal)""",
)


CHUNK_TABLES = {"document_chunk_sets", "document_chunks"}
CHUNK_SCHEMA = (
    """CREATE UNIQUE INDEX extraction_chunk_scope
        ON document_extractions(id,workspace,issuer_id,series_id,version,sha256)""",
    """CREATE TABLE document_chunk_sets (
        generation_id TEXT PRIMARY KEY REFERENCES document_structures(generation_id) ON DELETE CASCADE,
        workspace TEXT NOT NULL, issuer_id TEXT NOT NULL, series_id TEXT NOT NULL,
        version INTEGER NOT NULL, sha256 TEXT NOT NULL,
        binding TEXT NOT NULL CHECK(length(binding)=64),
        structure_digest TEXT NOT NULL CHECK(length(structure_digest)=64),
        config TEXT NOT NULL CHECK(json_valid(config)),
        summary TEXT NOT NULL CHECK(json_valid(summary)),
        UNIQUE(workspace,issuer_id,series_id,version),
        FOREIGN KEY(generation_id,workspace,issuer_id,series_id,version,sha256)
            REFERENCES document_extractions(id,workspace,issuer_id,series_id,version,sha256) ON DELETE CASCADE
    ) WITHOUT ROWID""",
    """CREATE TABLE document_chunks (
        generation_id TEXT NOT NULL REFERENCES document_chunk_sets(generation_id) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL CHECK(ordinal BETWEEN 1 AND 6000),
        chunk_id TEXT NOT NULL UNIQUE CHECK(length(chunk_id)=64),
        content_sha256 TEXT NOT NULL CHECK(length(content_sha256)=64),
        text TEXT NOT NULL CHECK(length(CAST(text AS BLOB)) BETWEEN 1 AND 8000),
        locator TEXT NOT NULL CHECK(json_valid(locator) AND length(CAST(locator AS BLOB)) <= 8192),
        PRIMARY KEY(generation_id,ordinal)
    ) WITHOUT ROWID""",
)


EMBEDDING_TABLES = {"document_embedding_sets"}

INTEGRATED_TABLES = {"integrated_reports", "integrated_reviews"}
INTEGRATED_SCHEMA = (
    """CREATE TABLE integrated_reports (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, stream TEXT NOT NULL,
        version INTEGER NOT NULL CHECK(version > 0), predecessor TEXT REFERENCES integrated_reports(id),
        created_at TEXT NOT NULL, fingerprint TEXT NOT NULL, reuse_key TEXT NOT NULL,
        payload TEXT CHECK(payload IS NULL OR json_valid(payload)), payload_hash TEXT,
        UNIQUE(stream, version), CHECK((payload IS NULL) = (payload_hash IS NULL))
    )""",
    "CREATE INDEX integrated_report_case ON integrated_reports(case_id, created_at DESC, id DESC)",
    """CREATE TABLE integrated_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT, report_id TEXT NOT NULL REFERENCES integrated_reports(id),
        reviewed_at TEXT NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload))
    )""",
    "CREATE INDEX integrated_review_report ON integrated_reviews(report_id, id)",
)
EMBEDDING_SCHEMA = (
    """CREATE TABLE document_embedding_sets (
        generation_id TEXT PRIMARY KEY REFERENCES document_chunk_sets(generation_id) ON DELETE CASCADE,
        source_id TEXT NOT NULL CHECK(length(source_id)=64),
        configuration_id TEXT NOT NULL CHECK(length(configuration_id)=64),
        vector_sha256 TEXT NOT NULL CHECK(length(vector_sha256)=64),
        count INTEGER NOT NULL CHECK(count BETWEEN 1 AND 1200),
        dimensions INTEGER NOT NULL CHECK(dimensions=384),
        vectors BLOB NOT NULL CHECK(typeof(vectors)='blob' AND length(vectors)=count*dimensions*4)
    ) WITHOUT ROWID""",
)


class DatabaseError(RuntimeError):
    pass


def open_connection(path, *, create=True):
    if sqlite.sqlite_version_info < (3, 51, 3):
        raise DatabaseError(f"SQLite {sqlite.sqlite_version} is unsupported for concurrent WAL. Use SQLite 3.51.3 or newer.")
    filename = path if create else Path(path).resolve().as_uri() + "?mode=rw"
    connection = sqlite.connect(filename, timeout=BUSY_TIMEOUT_MS / 1000, uri=not create)
    try:
        connection.row_factory = sqlite.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute("PRAGMA wal_autocheckpoint = 1000")
        return connection
    except BaseException:
        connection.close()
        raise


def backup_database(source: Path, destination: Path):
    """Create a new consistent backup, including committed WAL contents when present."""
    source, destination = source.resolve(), destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Reserve the file name exclusively. The backup API writes to this new file only.
    destination.touch(exist_ok=False)
    try:
        with closing(sqlite.connect(source.as_uri() + "?mode=ro", uri=True)) as original, closing(sqlite.connect(destination)) as backup:
            original.backup(backup)
            if backup.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise DatabaseError(f"Backup integrity check failed for {destination}")
    except Exception as error:
        raise DatabaseError(f"SQLite backup failed. Unverified destination: {destination}") from error
    return destination
