"""Versioned SQLite schema, connection settings and verified backup primitives."""

from contextlib import closing
from pathlib import Path

import pysqlite3 as sqlite


VERSION = 1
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


class DatabaseError(RuntimeError):
    pass


def open_connection(path):
    if sqlite.sqlite_version_info < (3, 51, 3):
        raise DatabaseError(f"SQLite {sqlite.sqlite_version} is unsupported for concurrent WAL. Use SQLite 3.51.3 or newer.")
    connection = sqlite.connect(path, timeout=BUSY_TIMEOUT_MS / 1000)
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
