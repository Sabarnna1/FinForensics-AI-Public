"""Versioned SQLite schema, connection settings and verified backup primitives."""

from contextlib import closing
from pathlib import Path

import pysqlite3 as sqlite


VERSION = 2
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
