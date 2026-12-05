import csv
import io
import json
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pydantic import TypeAdapter

from backend import contracts, exports
from backend.analysis import analyze
from backend.main import create_app
from backend.models import CompanyCase, SourceCell
from backend.store import Repository
from scripts.benchmark_phase13 import dense_renderer


CASE = "Listed:AUDIT"
ROUTE = f"/api/cases/{CASE}"
AUDIT = ROUTE + "/revisions"


def company():
    periods = [
        {"fiscal_year": year, "basis": basis, "currency": currency, "end_month": 3, "source": "Synthetic original",
         "amounts": {"revenue": 0, "inventory": 12, "debt": None, "profit": -2, "operating_cash_flow": 40,
                     "total_assets": 100, "total_liabilities_equity": 99, "receivables": 9},
         "observations": [{"statement": "Balance sheet", "source": trace(9)}],
         "provenance": {"revenue": trace(0), "receivables": trace(9)}}
        for year, basis, currency in ((2025, "Standalone", "INR"), (2026, "Standalone", "INR"),
                                       (2026, "Standalone", "USD"), (2026, "Consolidated", "INR"))
    ]
    return CompanyCase.model_validate({"company": "Synthetic Audit", "symbol": "AUDIT", "universe": "Listed",
                                       "statements": periods})


def trace(value, cell="A1"):
    return {"file": "=source.xlsx", "sheet": "Synthetic", "cell": cell, "label": "Reported",
            "unit": "crores", "raw": value, "raw_value": str(value)}


@pytest.fixture
def audit_case(tmp_path):
    path = tmp_path / "audit.sqlite3"
    repo = Repository(path)
    original = company()
    repo.store([original])
    with TestClient(create_app(path)) as client:
        yield repo, original, client


def replace(original, repo, index, **changes):
    statement = original.statements[index].model_copy(update=changes)
    update = original.model_copy(update={"statements": [statement]})
    repo.store([update], merge=True, replace=True, clear_missing=True)


def test_offline_schema_snapshot_routes_and_reference_integrity(tmp_path):
    path = tmp_path / "must-not-be-created.sqlite3"
    schema = create_app(path).openapi()
    assert not path.exists()
    assert json.loads(Path("docs/openapi.json").read_text(encoding="utf-8")) == schema
    for route in schema["paths"].values():
        for operation in route.values():
            for code, output in operation["responses"].items():
                assert output["content"], (operation["operationId"], code)
                assert all(entry["schema"] for entry in output["content"].values()), operation["operationId"]

    def references(value):
        if isinstance(value, dict):
            if "$ref" in value:
                assert value["$ref"].split("/")[-1] in schema["components"]["schemas"]
            for item in value.values():
                references(item)
        if isinstance(value, list):
            for item in value:
                references(item)

    references(schema)
    paths = schema["paths"]
    staged = paths["/api/import/workbooks/confirm"]["post"]
    body = staged["requestBody"]["content"]["application/json"]["schema"]
    assert body["required"] == ["upload_id", "mapping"]
    assert "blocks" in body["properties"]["mapping"]["properties"]
    assert "410" in staged["responses"]
    assert set(paths[ROUTE.replace(CASE, "{key}") + "/export/{format_}"]["get"]["responses"]["200"]["content"]) == {
        exports.CSV_MEDIA, exports.XLSX_MEDIA}
    amount = schema["components"]["schemas"]["StatementView"]["properties"]["amounts"]["additionalProperties"]
    assert {item["type"] for item in amount["anyOf"]} == {"number", "null"}


def test_cached_and_direct_payloads_match_documented_contract(audit_case):
    repo, original, client = audit_case
    detail = client.get(ROUTE + "?synthetic=false").json()
    contracts.CaseDetail.model_validate(detail)
    assert detail["analysis"] == analyze(original)
    expected = detail["analysis"]["periods"][-1]
    assert expected["beneish"]["score"] is None and expected["beneish"]["reason_code"]
    assert "coefficient" not in expected["signals"][0]
    posted = client.post("/api/cases", json=original.model_dump(mode="json"))
    assert posted.status_code == 201 and posted.json() == detail
    assert client.get(ROUTE + "?synthetic=false").json() == detail
    TypeAdapter(list[contracts.CaseSummary]).validate_python(client.get("/api/cases?synthetic=false").json())
    contracts.DigitHistory.model_validate(client.get(ROUTE + "/digits/history?synthetic=false").json())
    contracts.StatementDigits.model_validate(client.get(
        ROUTE + "/statement-digits", params={"synthetic": False, "statement": "Balance sheet"}).json())


def test_structured_errors_match_contract(audit_case):
    _, _, client = audit_case
    for url, status in ((AUDIT + "?limit=51", 422), (AUDIT + "?before_id=9999999999999999999999", 422),
                        (AUDIT + "?series=invalid", 422), ("/api/cases/Listed:absent/revisions", 404)):
        result = client.get(url)
        assert result.status_code == status
        contracts.ApiError.model_validate(result.json())
    payload = client.post("/api/import/workbooks/confirm", json={"upload_id": "bad", "mapping": {
        "company": "Synthetic", "symbol": "SYN", "universe": "Listed", "blocks": [
            {"id": "not-present", "basis": "Standalone", "currency": "INR", "unit": "crores", "periods": [1], "mapping": {}}]}})
    assert payload.status_code == 400 and contracts.ApiError.model_validate(payload.json()).code == "upload_id_invalid"


def test_revision_values_provenance_timestamp_and_read_only_snapshot(audit_case):
    repo, original, client = audit_case
    replace(original, repo, 1, amounts={"revenue": 75, "inventory": None, "debt": 0, "profit": 2,
            "operating_cash_flow": 60, "total_assets": 100, "receivables": 9},
            provenance={"revenue": SourceCell(**trace(75, "B2")), "receivables": SourceCell(**trace(9, "B3"))})
    with closing(repo.connect()) as con, con:
        con.execute("UPDATE period_revisions SET archived_at='2025-01-02 03:04:05'")
        before = list(map(tuple, con.execute("SELECT * FROM period_revisions")))
    response = client.get(AUDIT, params={"series": "Standalone:INR", "year": 2026})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    item = response.json()["items"][0]
    assert item["archived_at"] == "2025-01-02 03:04:05"
    previous = json.loads(before[0][-1])
    assert previous.pop("observations") and item["previous"] == previous
    assert "observations" not in item["current"]
    fields = {field["field"]: field for field in item["fields"]}
    assert fields["inventory"]["change"] == "removed" and fields["inventory"]["current"] is None
    assert fields["debt"]["change"] == "added" and fields["debt"]["current"] == 0
    assert fields["profit"]["percentage_reason"] == "negative_baseline"
    assert fields["revenue"]["previous"] == 0 and fields["revenue"]["absolute_change"] == 75
    assert fields["revenue"]["percentage_change"] is None and fields["revenue"]["percentage_reason"] == "zero_baseline"
    assert fields["revenue"]["previous_source"]["cell"] == "A1" and fields["revenue"]["current_source"]["cell"] == "B2"
    assert fields["receivables"]["change"] == "evidence_changed"
    assert fields["operating_cash_flow"]["percentage_change"] == 50
    assert any("do not reconcile" in warning for warning in item["previous_reconciliation"])
    with closing(repo.connect()) as con:
        assert list(map(tuple, con.execute("SELECT * FROM period_revisions"))) == before
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not con.execute("PRAGMA foreign_key_check").fetchall()


def test_revision_filters_keyset_cursor_and_index(audit_case, monkeypatch):
    repo, original, client = audit_case
    for index in (0, 2, 3, 1):
        replace(original, repo, index, amounts={"revenue": 1})
    for amount in (2, 3):
        replace(original, repo, 1, amounts={"revenue": amount})
    observed_sql = []
    connect = Repository.connect

    def traced(instance):
        con = connect(instance)
        con.set_trace_callback(observed_sql.append)
        return con

    monkeypatch.setattr(Repository, "connect", traced)
    scope = {"series": "Standalone:INR", "year": 2026, "limit": 2}
    first = client.get(AUDIT, params=scope).json()
    ids = [item["revision_id"] for item in first["items"]]
    assert len(ids) == 2 and ids[0] > ids[1] == first["next_before_id"]
    second = client.get(AUDIT, params={**scope, "before_id": first["next_before_id"]}).json()
    assert len(second["items"]) == 1 and second["items"][0]["revision_id"] < ids[1] and second["next_before_id"] is None
    assert len(client.get(AUDIT, params={"year": 2025}).json()["items"]) == 1
    assert len(client.get(AUDIT, params={"series": "Standalone:USD"}).json()["items"]) == 1
    assert client.get(AUDIT, params={"year": 2010}).json()["items"] == []
    assert all("digit_samples" not in sql.lower() for sql in observed_sql)
    with closing(repo.connect()) as con:
        plan = con.execute("""EXPLAIN QUERY PLAN SELECT id FROM period_revisions
            WHERE case_id=? AND basis=? AND currency=? AND fiscal_year=? AND id<? ORDER BY id DESC LIMIT ?""",
                           (CASE, "Standalone", "INR", 2026, 999, 10)).fetchall()
        assert any("period_revisions_scope" in row[-1] for row in plan)


def test_revision_export_scope_and_changed_fiscal_close(audit_case):
    repo, original, client = audit_case
    replace(original, repo, 1, amounts={"revenue": 20}, end_month=12,
            provenance={"revenue": SourceCell(**trace(20, "B2"))})
    replace(original, repo, 1, amounts={"revenue": 21}, end_month=12,
            provenance={"revenue": SourceCell(**trace(21, "B3"))})
    filters = {"series": "Standalone:INR", "year": 2026, "limit": 1}
    newest = client.get(AUDIT + "/export", params=filters)
    older = client.get(AUDIT + "/export", params={**filters, "before_id": newest.headers["x-next-before-id"]})
    assert older.status_code == 200 and "attachment" in older.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(older.content.decode("utf-8-sig"))))
    assert all(row["basis"] == "Standalone" and row["fiscal_year"] == "2026" for row in rows)
    assert next(row for row in rows if row["field"] == "end_month")["current"] == "12"
    amount = next(row for row in rows if row["field"] == "revenue")
    assert float(amount["previous"]) == 0 and amount["percentage_reason"] == "different_fiscal_close"
    assert amount["absolute_change"] == "" and amount["previous_file"] == "'=source.xlsx"
    assert amount["current_cell"] == "B3"


def test_sparse_xlsx_preserves_worksheet_xml_and_audit_values(audit_case, monkeypatch):
    _, original, _ = audit_case
    optimized, _ = exports.export_case(original, "xlsx")
    monkeypatch.setattr(exports, "render_xlsx", dense_renderer)
    legacy, _ = exports.export_case(original, "xlsx")
    with ZipFile(io.BytesIO(optimized)) as current, ZipFile(io.BytesIO(legacy)) as old:
        assert current.read("xl/worksheets/sheet1.xml") == old.read("xl/worksheets/sheet1.xml")
    book = load_workbook(io.BytesIO(optimized))
    assert book.active.freeze_panes == "I2" and book.active.auto_filter.ref == book.active.dimensions
    assert any("zero" in str(value).lower() for row in book.active.values for value in row if value is not None)
    book.close()
