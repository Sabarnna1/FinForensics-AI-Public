import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from backend.analysis import analyze, history_series
from backend.demo import demo_cases
from backend.main import case_detail, case_summary, create_app
from backend.models import CompanyCase, DigitSample, Statement
from backend.store import LATEST, PeriodConflict, Repository, case_id
from backend.store_schema import DatabaseError, sqlite


def fixture():
    original = demo_cases()[0]
    base = max(original.statements, key=lambda row: row.fiscal_year)
    year = base.fiscal_year
    trace = {"file": "synthetic.xlsx", "sheet": "Financials", "cell": "B12", "label": "Inventory",
             "unit": "lakhs", "raw": 0, "raw_value": "0.00"}
    latest = Statement.model_validate({**base.model_dump(), "end_month": 3, "provenance": {"inventory": trace},
                        "amounts": {**base.amounts, "inventory": 0, "reported_ebit": None}, "warnings": ["Synthetic warning"],
                        "observations": [{"statement": "Balance sheet", "source": trace, "reason": "Reported zero"}],
                        "market_equity": {"as_of": f"{year}-03-31", "value": 250, "source": "Synthetic close"}})
    statements = [row.model_copy(update={"end_month": 3}) for row in original.statements if row.fiscal_year != year]
    statements += [latest, latest.model_copy(update={"basis": "Standalone", "currency": "USD", "market_equity": None})]
    samples = [DigitSample(name="Synthetic annual", source="Synthetic ledger", eligible=True, independent_across_years=True,
                           fiscal_year=item.fiscal_year, basis=item.basis, currency=item.currency, unit="lakhs",
                           population="synthetic transactions", values=[float(i * multiplier) for i in range(1, 100)] + [None, 0])
               for multiplier, item in enumerate(reversed(statements), 1)]
    return CompanyCase(company="Synthetic migration fixture", symbol="MIG", universe="Listed", sector="Manufacturing",
                       company_type="public_manufacturing", altman_variant="original", statements=statements,
                       sample=DigitSample(name="Synthetic legacy", source="Synthetic ledger", values=[1, 2, 0, "NaN"]),
                       samples=samples)


def legacy(path, case, *, broken_archive=False):
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("CREATE TABLE cases (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        con.execute("""CREATE TABLE period_revisions (id INTEGER PRIMARY KEY, case_id TEXT NOT NULL, payload TEXT NOT NULL,
                    archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("INSERT INTO cases VALUES (?, ?)", (case_id(case), case.model_dump_json()))
        con.execute("INSERT INTO period_revisions VALUES (19, ?, ?, '2026-10-01 12:15:00')",
                    (case_id(case), "invalid JSON" if broken_archive else case.statements[0].model_dump_json()))


def test_legacy_migration_payload_analysis_archive_and_api(tmp_path):
    path, before = tmp_path / "legacy.sqlite3", fixture()
    legacy(path, before)
    key = case_id(before)
    with TestClient(create_app(path)) as client:
        result = client.get("/api/cases/" + key, params={"synthetic": False})
        assert result.status_code == 200
        assert result.json() == jsonable_encoder(case_detail(before, False))
        assert client.get("/api/cases?synthetic=false").json() == [case_summary(before, False)]
        previous = before.statements[0]
        params = {"synthetic": False, "series": previous.series, "start": previous.fiscal_year, "end": previous.fiscal_year}
        response = client.get(f"/api/cases/{key}/digits/history", params=params)
        assert response.json() == analyze(before, series=previous.series, start=previous.fiscal_year, end=previous.fiscal_year)["digit_history"]
        assert client.get(f"/api/cases/{key}/export/csv?synthetic=false").status_code == 200
        assert client.get(f"/api/cases/{key}/export/xlsx?synthetic=false").status_code == 200
    repo = Repository(path)
    after = repo.get(key)
    assert after.model_dump(mode="json") == before.model_dump(mode="json")
    assert repo.revisions(key, previous.basis, previous.currency, previous.fiscal_year) == [
        (19, "2026-10-01 12:15:00", previous)]
    for series in history_series(before):
        assert analyze(before, series=series[0].series) == analyze(after, series=series[0].series)
    assert len(list(tmp_path.glob("*.pre-v1-*.sqlite3"))) == 1
    with closing(repo.connect()) as con:
        assert con.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 1
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    with closing(sqlite3.connect(next(tmp_path.glob("*.pre-v1-*.sqlite3")))) as con:
        assert con.execute("SELECT payload FROM cases").fetchone()[0] == before.model_dump_json()


def test_failed_migration_rolls_back_pages_and_keeps_backup(tmp_path):
    path, before = tmp_path / "broken.sqlite3", fixture()
    legacy(path, before, broken_archive=True)
    with pytest.raises(DatabaseError, match="rolled back"):
        Repository(path).initialize()
    with closing(sqlite3.connect(path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 0
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert con.execute("SELECT payload FROM cases").fetchone()[0] == before.model_dump_json()
        assert con.execute("SELECT payload FROM period_revisions").fetchone()[0] == "invalid JSON"
        assert con.execute("SELECT name FROM sqlite_schema WHERE name='companies'").fetchone() is None
    assert len(list(tmp_path.glob("*.pre-v1-*.sqlite3"))) == 1


def test_fresh_wal_foreign_keys_unique_constraints_and_scoped_query_plans(tmp_path):
    repo = Repository(tmp_path / "fresh.sqlite3")
    before = fixture()
    repo.store([before])
    key = case_id(before)
    latest = repo.list_latest()[0]
    assert len(latest.statements) <= 2 and not latest.samples and latest.sample is None
    assert not any(row.observations for row in latest.statements)
    assert case_summary(latest, False) == case_summary(before, False)
    with closing(repo.connect()) as con:
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert con.execute("PRAGMA synchronous").fetchone()[0] == 2
        assert con.execute("PRAGMA busy_timeout").fetchone()[0] == 10000
        assert con.execute("PRAGMA wal_autocheckpoint").fetchone()[0] == 1000
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        for query in (
            "INSERT INTO financial_statements SELECT * FROM financial_statements LIMIT 1",
            """INSERT INTO digit_samples(case_id,basis,currency,fiscal_year,position,metadata,observations)
               SELECT case_id,basis,currency,fiscal_year,position,metadata,observations FROM digit_samples WHERE fiscal_year IS NULL""",
            """INSERT INTO digit_samples(case_id,basis,currency,fiscal_year,position,metadata,observations)
               SELECT case_id,basis,currency,fiscal_year,position,metadata,observations FROM digit_samples WHERE fiscal_year IS NOT NULL LIMIT 1""",
            """INSERT INTO digit_samples(case_id,basis,currency,fiscal_year,position,metadata,observations)
               SELECT case_id,basis,currency,1900,position,metadata,observations FROM digit_samples WHERE fiscal_year IS NOT NULL LIMIT 1""",
        ):
            with pytest.raises(sqlite.IntegrityError), con:
                con.execute(query)
        for table, index in (("financial_statements", "PRIMARY KEY"), ("digit_samples", "digit_samples_annual"),
                             ("period_revisions", "period_revisions_scope")):
            plan = con.execute(f"""EXPLAIN QUERY PLAN SELECT * FROM {table}
                WHERE case_id=? AND basis=? AND currency=? AND fiscal_year BETWEEN ? AND ?""", (key, "Standalone", "USD", 2023, 2026))
            assert any(index in row[3] for row in plan)
        assert any("SEARCH s USING PRIMARY KEY" in row[3] for row in con.execute("EXPLAIN QUERY PLAN " + LATEST))


def test_concurrent_wal_snapshot_and_atomic_batch_rollback(tmp_path):
    repo = Repository(tmp_path / "concurrent.sqlite3")
    current = fixture()
    key = case_id(current)
    repo.store([current])
    original = current.statements[0]
    earlier = original.model_copy(update={"fiscal_year": 1900, "market_equity": None})
    addition = current.model_copy(update={"statements": [earlier], "sample": None, "samples": []})
    complete = Event()

    def store_new_period():
        repo.store([addition], merge=True, projection="latest")
        complete.set()

    with ThreadPoolExecutor(max_workers=1) as pool, closing(repo.connect()) as reader:
        reader.execute("BEGIN")
        count = reader.execute("SELECT COUNT(*) FROM financial_statements").fetchone()[0]
        future = pool.submit(store_new_period)
        assert complete.wait(5), "The WAL writer did not commit while the reader was active"
        assert reader.execute("SELECT COUNT(*) FROM financial_statements").fetchone()[0] == count
        reader.commit()
        future.result()
    assert len(repo.get(key).statements) == count + 1
    conflict = original.model_copy(update={"amounts": {**original.amounts, "revenue": original.amounts["revenue"] + 50}})
    invalid = addition.model_copy(update={"statements": [conflict]})
    extra = addition.model_copy(update={"symbol": "NEW"})
    with pytest.raises(PeriodConflict):
        repo.store([extra, invalid], merge=True)
    assert repo.get(case_id(extra)) is None
    assert not repo.revisions(key)
    assert repo.get(key).samples == current.samples


def test_wal_backup_includes_committed_rows_while_reader_keeps_old_snapshot(tmp_path):
    from backend.store_schema import backup_database

    repo = Repository(tmp_path / "primary.sqlite3")
    value = fixture()
    with closing(repo.connect()) as reader:
        reader.execute("BEGIN")
        assert reader.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 0
        repo.store([value])
        backup = backup_database(repo.path, tmp_path / "backup.sqlite3")
        assert reader.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 0
    assert Repository(backup).get(case_id(value)) == value
