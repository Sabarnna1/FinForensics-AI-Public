import json
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from .models import MERGED_VINTAGE_WARNING, CompanyCase, DigitSample, Statement, different_exact_period, same_amount
from .store_schema import (
    DOCUMENT_SCHEMA, DOCUMENT_TABLES, DOCUMENT_VERSION, EXTRACTION_SCHEMA, EXTRACTION_TABLES,
    EXTRACTION_VERSION, REPORT_SCHEMA, REPORT_TABLES, REPORT_VERSION, SCHEMA, TABLES, VERSION,
    CHUNK_SCHEMA, CHUNK_TABLES, CHUNK_VERSION, EMBEDDING_SCHEMA, EMBEDDING_TABLES, EMBEDDING_VERSION,
    STRUCTURE_SCHEMA, STRUCTURE_TABLES, STRUCTURE_VERSION,
    INTEGRATED_SCHEMA, INTEGRATED_TABLES, INTEGRATED_VERSION,
    DatabaseError, backup_database, open_connection, sqlite,
)


class PeriodConflict(ValueError):
    pass


def merge_period(previous, incoming, replace, clear_missing):
    changed = [field for field, value in incoming.amounts.items()
               if previous.amounts.get(field) is not None and
               (clear_missing if value is None else not same_amount(value, previous.amounts[field]))]
    month_conflict = previous.end_month and incoming.end_month and previous.end_month != incoming.end_month
    date_conflict = different_exact_period(previous, incoming)
    market_equity = incoming.market_equity if "market_equity" in incoming.model_fields_set else previous.market_equity
    market_conflict = previous.market_equity is not None and market_equity != previous.market_equity
    documented_review = [field for field, value in incoming.documented_inputs.items()
                         if previous.documented_inputs.get(field) is not None and previous.documented_inputs[field] != value]
    if (changed or month_conflict or date_conflict or market_conflict or documented_review) and not replace:
        differences = ", ".join([*changed, *documented_review]) or ("market equity" if market_conflict else "fiscal period")
        raise PeriodConflict(f"FY {incoming.fiscal_year} ({incoming.series}) conflicts with saved figures "
                             f"({differences}). Confirm a revision to update it.")
    if month_conflict or date_conflict:
        return incoming.model_copy(update={"restated": True, "warnings": [
            *incoming.warnings, "Fiscal reporting interval changed. The previous period version is archived."]})
    amounts = previous.amounts.copy()
    amount_issues = previous.amount_issues.copy()
    provenance = previous.provenance.copy()
    for field, value in incoming.amounts.items():
        old = amounts.get(field)
        if old is not None and (value is None and not clear_missing or value is not None and value != old and
                                not replace and same_amount(value, old)):
            continue
        if field in incoming.provenance:
            provenance[field] = incoming.provenance[field]
        elif amounts.get(field) != value:
            provenance.pop(field, None)
        amounts[field] = value
        amount_issues.pop(field, None)
        if field in incoming.amount_issues:
            amount_issues[field] = incoming.amount_issues[field]
    warnings = list(dict.fromkeys(previous.warnings + incoming.warnings))
    if previous.end_month != incoming.end_month and (previous.end_month is None or incoming.end_month is None) and incoming.amounts:
        warnings.append("One merged source omits the fiscal year-end month. Confirm that all source amounts use the same period.")
    if previous.restated != incoming.restated and incoming.amounts:
        warnings.append(MERGED_VINTAGE_WARNING)
    if changed or market_conflict:
        warnings.append("Saved figures were revised. The previous version is archived.")
    sources = " · ".join(dict.fromkeys([*previous.source.split(" · "), *incoming.source.split(" · ")]))
    kinds = {item.statement for item in incoming.observations}
    observations = [item for item in previous.observations if item.statement not in kinds] + incoming.observations
    documented = {field: item for field, item in {**previous.documented_inputs, **incoming.documented_inputs}.items() if item is not None}
    result = incoming.model_copy(update={"amounts": amounts, "amount_issues": amount_issues,
                                       "provenance": provenance, "warnings": list(dict.fromkeys(warnings)),
                                       "market_equity": market_equity, "observations": observations,
                                       "source": sources[:2000], "restated": previous.restated or incoming.restated or bool(changed),
                                       "end_month": incoming.end_month or previous.end_month,
                                       "fiscal_start": incoming.fiscal_start or previous.fiscal_start,
                                       "fiscal_end": incoming.fiscal_end or previous.fiscal_end,
                                       "documented_inputs": documented})
    return result.validate_period_scope().validate_input_evidence()



META = ("company", "symbol", "universe", "sector", "company_type", "altman_variant")
PERIOD_SCOPE = {"basis", "currency", "fiscal_year", "end_month"}
PERIOD_COLS = "basis, currency, fiscal_year, end_month, position, payload"
SERIES_RANK = """
    SELECT case_id, basis, currency, MAX(fiscal_year) AS newest,
           ROW_NUMBER() OVER (PARTITION BY case_id ORDER BY MAX(fiscal_year) DESC,
               basis = 'Consolidated' DESC, COUNT(*) DESC, currency DESC) AS rank
    FROM financial_statements {filter} GROUP BY case_id, basis, currency
"""
LATEST = """
    WITH ranked AS ({rank})
    SELECT c.*, s.basis, s.currency, s.fiscal_year, s.end_month, s.position, s.payload
    FROM companies c JOIN ranked r ON r.case_id = c.id AND r.rank = 1
    JOIN financial_statements s ON s.case_id = r.case_id AND s.basis = r.basis AND s.currency = r.currency
        AND s.fiscal_year BETWEEN r.newest - 1 AND r.newest
    ORDER BY c.id, s.position
""".format(rank=SERIES_RANK.format(filter=""))


def case_id(case):
    return f"{case.universe}:{case.symbol}"


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def period_values(key, row):
    return key, row.basis, row.currency, row.fiscal_year


def read_statement(record):
    data = json.loads(record["payload"])
    data.update({field: record[field] for field in PERIOD_SCOPE})
    if "observations" in record.keys():
        data["observations"] = json.loads(record["observations"])
    return Statement.model_validate(data)


def read_sample(record):
    return DigitSample.model_validate({**json.loads(record["metadata"]), "values": json.loads(record["observations"])})


def write_company(con, key, metadata):
    con.execute("""INSERT INTO companies VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET company=excluded.company, sector=excluded.sector,
            company_type=excluded.company_type, altman_variant=excluded.altman_variant""",
        (key, *(metadata[field] for field in META)))


def write_statement(con, key, row, position):
    data = row.model_dump(mode="json", exclude=PERIOD_SCOPE)
    observations = encode(data.pop("observations"))
    documented = {field: item for field, item in data.pop("documented_inputs", {}).items() if item is not None}
    if documented:
        data["documented_inputs"] = documented
    con.execute("""INSERT INTO financial_statements VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(case_id, basis, currency, fiscal_year) DO UPDATE SET end_month=excluded.end_month,
            position=excluded.position, payload=excluded.payload, observations=excluded.observations""",
        (*period_values(key, row), row.end_month, position, encode(data), observations))


def write_sample(con, key, sample, position=None):
    data = sample.model_dump(mode="json")
    observations = encode(data.pop("values"))
    scope = (None, None, None) if position is None else (sample.basis, sample.currency, sample.fiscal_year)
    con.execute("""INSERT INTO digit_samples(case_id, basis, currency, fiscal_year, position, metadata, observations)
        VALUES (?, ?, ?, ?, ?, ?, ?)""", (key, *scope, position, encode(data), observations))


class Repository:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self._initialized = False
        self.schema_version = None
        self._initialization_lock = Lock()

    def initialize(self):
        with self._initialization_lock:
            if self._initialized:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with closing(open_connection(self.path)) as con:
                    if con.execute("PRAGMA user_version").fetchone()[0] == 0:
                        with con:
                            con.execute("BEGIN IMMEDIATE")
                            if con.execute("PRAGMA user_version").fetchone()[0] == 0:
                                self._migrate(con)
                    version = con.execute("PRAGMA user_version").fetchone()[0]
                    self._verify_schema(con, version)
                    if con.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                        if con.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                            raise DatabaseError("SQLite could not enable WAL on this database file.")
                self.schema_version = version
                self._initialized = True
            except (sqlite.Error, OSError) as error:
                raise DatabaseError(f"Cannot initialize SQLite at {self.path}: {error}") from error

    def _migrate(self, con):
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        legacy = "cases" in tables
        if tables - {"cases", "period_revisions"} or (tables and not legacy):
            raise DatabaseError("Unrecognized unversioned database. Existing data was left in place.")
        backup = None
        if legacy:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = backup_database(self.path, self.path.with_name(f"{self.path.name}.pre-v1-{stamp}.sqlite3"))
        try:
            if "period_revisions" in tables:
                con.execute("ALTER TABLE period_revisions RENAME TO legacy_period_revisions")
            for statement in SCHEMA:
                con.execute(statement)
            counts = [0, 0, 0, 0]
            if legacy:
                for legacy_row in con.execute("SELECT id, payload FROM cases ORDER BY id"):
                    key = legacy_row["id"]
                    case = CompanyCase.model_validate_json(legacy_row["payload"])
                    if key != case_id(case):
                        raise ValueError(f"Case identity mismatch for {key}")
                    self._save_case(con, case, merge=False, replace=False, clear_missing=False)
                    restored = self._get(con, key)
                    if encode(restored.model_dump(mode="json")) != encode(case.model_dump(mode="json")):
                        raise ValueError(f"Canonical comparison failed for {key}")
                    counts[0] += 1
                    counts[1] += len(case.statements)
                    counts[2] += len(case.samples) + (case.sample is not None)
                if "period_revisions" in tables:
                    for record in con.execute("SELECT id, case_id, payload, archived_at FROM legacy_period_revisions ORDER BY id"):
                        snapshot = Statement.model_validate_json(record["payload"])
                        con.execute("""INSERT INTO period_revisions(id, case_id, basis, currency, fiscal_year, archived_at, payload)
                            VALUES (?, ?, ?, ?, ?, ?, ?)""",
                            (record["id"], *period_values(record["case_id"], snapshot), record["archived_at"], record["payload"]))
                        counts[3] += 1
                actual = [con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                          for table in ("companies", "financial_statements", "digit_samples", "period_revisions")]
                if counts != actual or con.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Migration row counts or foreign keys failed verification")
                if "period_revisions" in tables:
                    con.execute("DROP TABLE legacy_period_revisions")
                con.execute("DROP TABLE cases")
            con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                        (1, "Normalize Phase 1 case histories" if legacy else "Initialize relational case storage",
                         backup.name if backup else None))
            con.execute("PRAGMA user_version = 1")
            if not legacy:
                self._add_report_schema(con, None)
                self._add_document_schema(con, None)
                self._add_extraction_schema(con, None)
                self._add_structure_schema(con, None)
                self._add_chunk_schema(con, None)
                self._add_embedding_schema(con, None)
        except (sqlite.Error, ValueError) as error:
            recovery = f" Backup: {backup}." if backup else ""
            raise DatabaseError(f"SQLite migration rolled back. {str(error).splitlines()[0]}.{recovery}") from error

    @staticmethod
    def _verify_schema(con, version):
        if version not in (1, REPORT_VERSION, DOCUMENT_VERSION, EXTRACTION_VERSION, STRUCTURE_VERSION, CHUNK_VERSION,
                           EMBEDDING_VERSION, INTEGRATED_VERSION):
            raise DatabaseError(f"Unsupported SQLite schema version {version}. Expected schema 1 through {VERSION}.")
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        required = TABLES | REPORT_TABLES if version >= REPORT_VERSION else TABLES
        if version >= DOCUMENT_VERSION:
            required |= DOCUMENT_TABLES
        if version >= EXTRACTION_VERSION:
            required |= EXTRACTION_TABLES
        if version >= STRUCTURE_VERSION:
            required |= STRUCTURE_TABLES
        if version >= CHUNK_VERSION:
            required |= CHUNK_TABLES
        if version >= EMBEDDING_VERSION:
            required |= EMBEDDING_TABLES
        if version >= INTEGRATED_VERSION:
            required |= INTEGRATED_TABLES
        optional = REPORT_TABLES | DOCUMENT_TABLES | EXTRACTION_TABLES | STRUCTURE_TABLES | CHUNK_TABLES | EMBEDDING_TABLES | INTEGRATED_TABLES
        if (not required <= tables or optional & (tables - required)
                or not con.execute("SELECT 1 FROM schema_migrations WHERE version=?", (version,)).fetchone()):
            raise DatabaseError("SQLite schema does not match the recorded version.")

    @staticmethod
    def _add_report_schema(con, backup):
        for statement in REPORT_SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                    (REPORT_VERSION, "Add versioned financial brief storage", backup.name if backup else None))
        con.execute(f"PRAGMA user_version = {REPORT_VERSION}")

    @staticmethod
    def _add_document_schema(con, backup):
        for statement in DOCUMENT_SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                    (DOCUMENT_VERSION, "Add local issuer filings and publication history", backup.name if backup else None))
        con.execute(f"PRAGMA user_version = {DOCUMENT_VERSION}")

    @staticmethod
    def _add_extraction_schema(con, backup):
        for statement in EXTRACTION_SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                    (EXTRACTION_VERSION, "Add scoped native PDF extraction generations", backup.name if backup else None))
        con.execute(f"PRAGMA user_version = {EXTRACTION_VERSION}")

    def migrate_reports(self):
        """Explicitly upgrade an existing v1 file with a consistent, verified pre-v2 backup."""
        return self._upgrade(1, REPORT_VERSION, self._add_report_schema, "Report")

    def migrate_documents(self):
        """Explicitly upgrade an existing v2 file with a consistent, verified pre-v3 backup."""
        return self._upgrade(REPORT_VERSION, DOCUMENT_VERSION, self._add_document_schema, "Document")

    def migrate_extractions(self):
        return self._upgrade(DOCUMENT_VERSION, EXTRACTION_VERSION, self._add_extraction_schema, "Extraction")

    @staticmethod
    def _add_structure_schema(con, backup):
        for statement in STRUCTURE_SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                    (STRUCTURE_VERSION, "Add reviewed documentary structure locations", backup.name if backup else None))
        con.execute(f"PRAGMA user_version = {STRUCTURE_VERSION}")

    def migrate_structures(self):
        return self._upgrade(EXTRACTION_VERSION, STRUCTURE_VERSION, self._add_structure_schema, "Structure")

    @staticmethod
    def _add_chunk_schema(con, backup):
        for statement in CHUNK_SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                    (CHUNK_VERSION, "Add scoped documentary narrative chunks", backup.name if backup else None))
        con.execute(f"PRAGMA user_version = {CHUNK_VERSION}")

    def migrate_chunks(self):
        return self._upgrade(STRUCTURE_VERSION, CHUNK_VERSION, self._add_chunk_schema, "Chunk")

    @staticmethod
    def _add_embedding_schema(con, backup):
        for statement in EMBEDDING_SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                    (EMBEDDING_VERSION, "Add local scoped narrative vectors", backup.name if backup else None))
        con.execute(f"PRAGMA user_version = {EMBEDDING_VERSION}")

    def migrate_embeddings(self):
        return self._upgrade(CHUNK_VERSION, EMBEDDING_VERSION, self._add_embedding_schema, "Embedding")

    @staticmethod
    def _add_integrated_schema(con, backup):
        for statement in INTEGRATED_SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description, backup_file) VALUES (?, ?, ?)",
                    (INTEGRATED_VERSION, "Add integrated investigation and claim review history", backup.name if backup else None))
        con.execute(f"PRAGMA user_version = {INTEGRATED_VERSION}")

    def migrate_integrated(self):
        return self._upgrade(EMBEDDING_VERSION, INTEGRATED_VERSION, self._add_integrated_schema, "Integrated reporting")

    def _upgrade(self, expected, target, apply, label):
        if not self.path.is_file():
            raise DatabaseError("The selected database file does not exist.")
        backup = None
        try:
            with self._initialization_lock:
                with closing(open_connection(self.path, create=False)) as con, con:
                    con.execute("BEGIN IMMEDIATE")
                    version = con.execute("PRAGMA user_version").fetchone()[0]
                    self._verify_schema(con, version)
                    if version < expected:
                        raise DatabaseError(f"Apply the explicit v{expected} migration first.")
                    if version == expected:
                        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                        backup = backup_database(self.path, self.path.with_name(f"{self.path.name}.pre-v{target}-{stamp}.sqlite3"))
                        apply(con, backup)
                        self._verify_schema(con, target)
                    if con.execute("PRAGMA foreign_key_check").fetchone() or con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise DatabaseError(f"{label} migration failed SQLite integrity or foreign key checks.")
                self._initialized = False
            return backup
        except (sqlite.Error, OSError, DatabaseError) as error:
            recovery = f" Verified backup: {backup}." if backup else ""
            raise DatabaseError(f"{label} migration rolled back. {error}.{recovery}") from error

    def connect(self):
        self.initialize()
        return open_connection(self.path)

    def list(self):
        with closing(self.connect()) as con, con:
            con.execute("BEGIN")
            return [self._get(con, row[0]) for row in con.execute("SELECT id FROM companies ORDER BY id")]

    def list_latest(self):
        """Get only the latest default series period and its possible predecessor."""
        cases = {}
        with closing(self.connect()) as con:
            for record in con.execute(LATEST):
                key = record["id"]
                if key not in cases:
                    cases[key] = {**{field: record[field] for field in META}, "statements": []}
                cases[key]["statements"].append(read_statement(record))
        return [CompanyCase.model_validate(case) for case in cases.values()]

    def get(self, key, *, include_observations=True, include_samples=True):
        with closing(self.connect()) as con, con:
            con.execute("BEGIN")
            return self._get(con, key, include_observations=include_observations, include_samples=include_samples)

    def case_snapshot(self, key, *, include_observations=False, include_samples=True):
        with closing(self.connect()) as con, con:
            con.execute("BEGIN")
            return self._snapshot(con, key, include_observations=include_observations, include_samples=include_samples)

    @staticmethod
    def _snapshot(con, key, *, include_observations=True, include_samples=True):
        row = con.execute("SELECT * FROM companies WHERE id=?", (key,)).fetchone()
        if row is None:
            return None
        projection = PERIOD_COLS + (", observations" if include_observations else "")
        rows = con.execute(f"SELECT {projection} FROM financial_statements WHERE case_id=? ORDER BY position", (key,))
        data = {field: row[field] for field in META}
        statements = [dict(period) for period in rows]
        samples = [dict(sample) for sample in con.execute(
            "SELECT fiscal_year, metadata, observations FROM digit_samples WHERE case_id=? ORDER BY position",
            (key,))] if include_samples else []
        return data, statements, samples

    @staticmethod
    def hydrate_snapshot(snapshot):
        metadata, statements, samples = snapshot
        data = {**metadata, "statements": [read_statement(period) for period in statements], "samples": []}
        for sample in samples:
            if sample["fiscal_year"] is None:
                data["sample"] = read_sample(sample)
            else:
                data["samples"].append(read_sample(sample))
        return CompanyCase.model_validate(data)

    @classmethod
    def _get(cls, con, key, **options):
        snapshot = cls._snapshot(con, key, **options)
        return cls.hydrate_snapshot(snapshot) if snapshot is not None else None

    def digit_scope(self, key, series, start, end, *, raw=False):
        """Return reporting scope and selected annual samples without statement payloads."""
        with closing(self.connect()) as con, con:
            con.execute("BEGIN")
            if not con.execute("SELECT 1 FROM companies WHERE id=?", (key,)).fetchone():
                return None
            if series is None:
                row = con.execute(f"SELECT basis, currency FROM ({SERIES_RANK.format(filter='WHERE case_id=?')}) WHERE rank=1",
                                  (key,)).fetchone()
                basis, currency = row
            else:
                basis, _, currency = series.partition(":")
                if not con.execute("""SELECT 1 FROM financial_statements WHERE case_id=? AND basis=? AND currency=? LIMIT 1""",
                                   (key, basis, currency)).fetchone():
                    raise ValueError("Unknown reporting series")
            bounds = (key, basis, currency, start if start is not None else 1900, end if end is not None else 2199)
            if not con.execute("""SELECT 1 FROM financial_statements WHERE case_id=? AND basis=? AND currency=?
                               AND fiscal_year BETWEEN ? AND ? LIMIT 1""", bounds).fetchone():
                raise ValueError("No available fiscal years in the requested range")
            rows = con.execute("""SELECT metadata, observations FROM digit_samples WHERE case_id=? AND basis=? AND currency=?
                               AND fiscal_year BETWEEN ? AND ? ORDER BY fiscal_year""", bounds)
            return basis, currency, [dict(row) if raw else read_sample(row) for row in rows]

    def revisions(self, key, basis=None, currency=None, year=None):
        clauses = ["case_id=?"]
        parameters = [key]
        for column, value in (("basis", basis), ("currency", currency), ("fiscal_year", year)):
            if value is not None:
                clauses.append(f"{column}=?")
                parameters.append(value)
        with closing(self.connect()) as con:
            rows = con.execute(f"SELECT id, archived_at, payload FROM period_revisions WHERE {' AND '.join(clauses)} ORDER BY id",
                               parameters)
            return [(row["id"], row["archived_at"], Statement.model_validate_json(row["payload"])) for row in rows]

    def revision_page(self, key, series=None, year=None, before_id=None, limit=20):
        """Read a bounded audit page and current counterparts in one SQLite snapshot."""
        clauses, parameters = ["r.case_id=?"], [key]
        if series is not None:
            basis, separator, currency = series.partition(":")
            if not separator or basis not in {"Standalone", "Consolidated"} or len(currency) != 3 or not (
                currency.isascii() and currency.isalpha() and currency.isupper()
            ):
                raise ValueError("Choose a reporting series such as Standalone:INR")
            clauses.extend(("r.basis=?", "r.currency=?"))
            parameters.extend((basis, currency))
        if year is not None:
            clauses.append("r.fiscal_year=?")
            parameters.append(year)
        if before_id is not None:
            clauses.append("r.id<?")
            parameters.append(before_id)
        with closing(self.connect()) as con, con:
            con.execute("BEGIN")
            if not con.execute("SELECT 1 FROM companies WHERE id=?", (key,)).fetchone():
                return None
            # Select only IDs for the lookahead and discard archived digit observations in SQL.
            keys = con.execute(f"""SELECT r.id FROM period_revisions r
                WHERE {' AND '.join(clauses)} ORDER BY r.id DESC LIMIT ?""", (*parameters, limit + 1)).fetchall()
            ids = [row["id"] for row in keys[:limit]]
            if not ids:
                return [], None
            records = con.execute(f"""SELECT r.id, r.archived_at, r.fiscal_year, r.basis, r.currency,
                    json_remove(r.payload, '$.observations') AS previous, s.payload AS current, s.end_month
                FROM period_revisions r LEFT JOIN financial_statements s
                    ON s.case_id=r.case_id AND s.basis=r.basis AND s.currency=r.currency AND s.fiscal_year=r.fiscal_year
                WHERE r.id IN ({','.join('?' for _ in ids)}) ORDER BY r.id DESC""", ids)
            current = {}
            result = []
            for row in records:
                scope = row["basis"], row["currency"], row["fiscal_year"]
                if scope not in current:
                    current[scope] = read_statement({"payload": row["current"], "basis": scope[0],
                        "currency": scope[1], "fiscal_year": scope[2], "end_month": row["end_month"]}) if row["current"] else None
                result.append((row["id"], row["archived_at"], Statement.model_validate_json(row["previous"]), current[scope]))
            return result, ids[-1] if len(keys) > limit else None

    @staticmethod
    def _save_case(con, case, merge, replace, clear_missing):
        key = case_id(case)
        prior_company = con.execute("SELECT * FROM companies WHERE id=?", (key,)).fetchone()
        metadata = {field: getattr(case, field) for field in META}
        if prior_company and merge:
            if case.sector == "Unknown" and not clear_missing:
                metadata["sector"] = prior_company["sector"]
            for field in ("company_type", "altman_variant"):
                if field not in case.model_fields_set:
                    metadata[field] = prior_company[field]
        write_company(con, key, metadata)
        if not merge:
            con.execute("DELETE FROM digit_samples WHERE case_id=?", (key,))
            con.execute("DELETE FROM financial_statements WHERE case_id=?", (key,))
        position = con.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM financial_statements WHERE case_id=?", (key,)).fetchone()[0]
        for row in case.statements:
            old_record = con.execute(f"""SELECT {PERIOD_COLS}, observations FROM financial_statements
                WHERE case_id=? AND basis=? AND currency=? AND fiscal_year=?""", period_values(key, row)).fetchone() if merge else None
            if old_record is None:
                write_statement(con, key, row, position)
                position += 1
                continue
            old = read_statement(old_record)
            updated = merge_period(old, row, replace, clear_missing)
            if replace and any(getattr(old, field) != getattr(updated, field) for field in (
                "amounts", "end_month", "fiscal_start", "fiscal_end", "market_equity", "documented_inputs",
            )):
                con.execute("""INSERT INTO period_revisions(case_id, basis, currency, fiscal_year, payload) VALUES (?, ?, ?, ?, ?)""",
                            (*period_values(key, old), old.model_dump_json()))
            write_statement(con, key, updated, old_record["position"])
        if case.sample is not None:
            con.execute("DELETE FROM digit_samples WHERE case_id=? AND fiscal_year IS NULL", (key,))
            write_sample(con, key, case.sample)
        if case.samples:
            con.execute("DELETE FROM digit_samples WHERE case_id=? AND fiscal_year IS NOT NULL", (key,))
            for index, sample in enumerate(case.samples):
                write_sample(con, key, sample, index)
        return key

    def store(self, cases, merge=False, replace=False, clear_missing=False, *, projection="full"):
        stored = []
        with closing(self.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            for case in cases:
                key = self._save_case(con, case, merge, replace, clear_missing)
                if projection == "latest":
                    rows = con.execute(LATEST_ONE, (key,)).fetchall()
                    stored.append(CompanyCase.model_validate({
                        **{field: rows[0][field] for field in META}, "statements": [read_statement(row) for row in rows]}))
                else:
                    stored.append(self._get(con, key, include_observations=projection == "full"))
        return stored

    def set_sample(self, key, sample: DigitSample | None, *, include_observations=True):
        with closing(self.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            if not con.execute("SELECT 1 FROM companies WHERE id=?", (key,)).fetchone():
                return None
            if sample and sample.fiscal_year is not None:
                scope = period_values(key, sample)
                if not con.execute("""SELECT 1 FROM financial_statements WHERE case_id=? AND basis=? AND currency=? AND fiscal_year=?""",
                                   scope).fetchone():
                    raise ValueError("Digit sample must match a saved fiscal year, reporting basis and currency")
                con.execute("DELETE FROM digit_samples WHERE case_id=? AND basis=? AND currency=? AND fiscal_year=?", scope)
                position = con.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM digit_samples WHERE case_id=? AND fiscal_year IS NOT NULL",
                                       (key,)).fetchone()[0]
                write_sample(con, key, sample, position)
            else:
                con.execute("DELETE FROM digit_samples WHERE case_id=? AND fiscal_year IS NULL", (key,))
                if sample:
                    write_sample(con, key, sample)
            return self._get(con, key, include_observations=include_observations)


LATEST_ONE = LATEST.replace(SERIES_RANK.format(filter=""), SERIES_RANK.format(filter="WHERE case_id=?"))

REPORT_COLUMNS = """id, case_id, synthetic, series, start_year, end_year, mode, stream_key, reuse_key,
    version, previous_report_id, created_at, deleted_at, review_status, validation_status, metadata"""


class IntegratedStore:
    """Versioned payloads and append-only reviews. Source access is handled by the service."""
    def __init__(self, repository):
        self.repository = repository

    def available(self):
        self.repository.initialize()
        return self.repository.schema_version >= INTEGRATED_VERSION

    def get(self, case, id_):
        with closing(self.repository.connect()) as con:
            return con.execute("SELECT * FROM integrated_reports WHERE case_id=? AND id=?", (case, id_)).fetchone()

    def history(self, case, before, limit):
        query = "SELECT * FROM integrated_reports WHERE case_id=?"
        args = (case,)
        if before:
            query += " AND (created_at,id)<(?,?)"
            args += (before["created_at"], before["id"])
        with closing(self.repository.connect()) as con:
            return con.execute(query+" ORDER BY created_at DESC,id DESC LIMIT ?", (*args, limit)).fetchall()

    def reusable(self, case, stream, key):
        with closing(self.repository.connect()) as con:
            return con.execute("""SELECT * FROM integrated_reports WHERE case_id=? AND stream=? AND reuse_key=?
                    ORDER BY version DESC LIMIT 1""", (case, stream, key)).fetchone()

    def publish(self, case, stream, id_, stamp, fingerprint, key, payload, checksum, force):
        with closing(self.repository.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            if not force:
                existing = con.execute("""SELECT id,payload FROM integrated_reports WHERE stream=? AND reuse_key=?
                                    ORDER BY version DESC LIMIT 1""", (stream, key)).fetchone()
                if existing and existing["payload"] is not None:
                    return existing["id"], "reused"
            previous = con.execute("SELECT id,version FROM integrated_reports WHERE stream=? ORDER BY version DESC LIMIT 1", (stream,)).fetchone()
            con.execute("INSERT INTO integrated_reports VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (id_, case, stream, previous["version"]+1 if previous else 1, previous["id"] if previous else None,
                         stamp, fingerprint, key, payload, checksum))
            return id_, "created"

    def reviews(self, report):
        with closing(self.repository.connect()) as con:
            return con.execute("SELECT id,reviewed_at,payload FROM integrated_reviews WHERE report_id=? ORDER BY id", (report,)).fetchall()

    def review(self, case, report, stamp, payload, claim_index):
        with closing(self.repository.connect()) as con, con:
            row = con.execute("""INSERT INTO integrated_reviews(report_id,reviewed_at,payload)
                SELECT id,?,? FROM integrated_reports WHERE case_id=? AND id=? AND payload IS NOT NULL
                AND (SELECT count(*) FROM integrated_reviews WHERE report_id=integrated_reports.id)<100
                AND NOT EXISTS (SELECT 1 FROM integrated_reviews WHERE report_id=integrated_reports.id
                    AND json_extract(payload,'$.claim_index')=? AND json_extract(payload,'$.decision') IN ('insufficient','rejected'))
                RETURNING id""", (stamp, payload, case, report, claim_index)).fetchone()
            return row is not None

    def erase(self, case, report):
        with closing(self.repository.connect()) as con, con:
            changed = con.execute("UPDATE integrated_reports SET payload=NULL,payload_hash=NULL WHERE case_id=? AND id=?", (case, report)).rowcount
            if changed:
                con.execute("DELETE FROM integrated_reviews WHERE report_id=?", (report,))
            return bool(changed)


class ReportStore:
    def __init__(self, repository):
        self.repository = repository

    @property
    def available(self):
        self.repository.initialize()
        return self.repository.schema_version >= REPORT_VERSION

    def page(self, scope, before_id, limit):
        with closing(self.repository.connect()) as con:
            rows = con.execute(f"""SELECT {REPORT_COLUMNS}, payload, payload_hash FROM ai_reports
                WHERE case_id=? AND synthetic=? AND series=? AND start_year=? AND end_year=?
                AND (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?""", (*scope, before_id, before_id, limit))
            return [dict(row) for row in rows]

    def get(self, case, synthetic, id_):
        with closing(self.repository.connect()) as con:
            row = con.execute("""SELECT * FROM ai_reports WHERE case_id=? AND synthetic=? AND id=?""",
                              (case, synthetic, id_)).fetchone()
            return dict(row) if row else None

    def reusable(self, scope, mode, stream, reuse_key):
        # The newest tombstone for an identity blocks implicit reuse of older versions of it.
        with closing(self.repository.connect()) as con:
            row = con.execute("""SELECT * FROM ai_reports WHERE stream_key=? AND reuse_key=?
                AND case_id=? AND synthetic=? AND series=? AND start_year=? AND end_year=? AND mode=?
                ORDER BY id DESC LIMIT 1""", (stream, reuse_key, *scope, mode)).fetchone()
            return dict(row) if row else None

    def claim(self, lease, token):
        with closing(self.repository.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM ai_report_leases WHERE expires_at <= unixepoch()")
            # Groq has bounded timeouts and connection retries. A crashed worker cannot hold the lease forever.
            return con.execute("INSERT OR IGNORE INTO ai_report_leases VALUES (?, ?, unixepoch() + 300)",
                               (lease, token)).rowcount == 1

    def release(self, lease, token):
        with closing(self.repository.connect()) as con, con:
            con.execute("DELETE FROM ai_report_leases WHERE stream_key=? AND token=?", (lease, token))

    def save(self, scope, mode, stream, reuse_key, metadata, payload, payload_hash, *, lease, token):
        with closing(self.repository.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            owned = con.execute("""SELECT 1 FROM ai_report_leases
                WHERE stream_key=? AND token=? AND expires_at > unixepoch()""", (lease, token)).fetchone()
            if not owned:
                return None
            previous = con.execute("""SELECT id, version FROM ai_reports WHERE stream_key=?
                ORDER BY version DESC LIMIT 1""", (stream,)).fetchone()
            version = previous["version"] + 1 if previous else 1
            previous_id = previous["id"] if previous else None
            created = con.execute("""INSERT INTO ai_reports(
                    case_id, synthetic, series, start_year, end_year, mode, stream_key, reuse_key,
                    version, previous_report_id, metadata, payload, payload_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*scope, mode, stream, reuse_key, version, previous_id, encode(metadata), payload, payload_hash))
            row = con.execute(f"SELECT {REPORT_COLUMNS} FROM ai_reports WHERE id=?", (created.lastrowid,)).fetchone()
            con.execute("DELETE FROM ai_report_leases WHERE stream_key=? AND token=?", (lease, token))
            return dict(row)

    def delete(self, case, synthetic, id_):
        with closing(self.repository.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("""UPDATE ai_reports SET payload=NULL, payload_hash=NULL, validation_status='withheld',
                metadata=json_remove(metadata, '$.usage', '$.duration_ms', '$.generation_settings'),
                deleted_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE case_id=? AND synthetic=? AND id=? AND deleted_at IS NULL""",
                (case, synthetic, id_))
            row = con.execute(f"""SELECT {REPORT_COLUMNS} FROM ai_reports
                WHERE case_id=? AND synthetic=? AND id=?""", (case, synthetic, id_)).fetchone()
            return dict(row) if row else None
