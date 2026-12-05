import csv
import io
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from backend.analysis import analyze
from backend.demo import demo_cases
from backend.imports import period_info
from backend.main import create_app
from backend.models import CompanyCase, DigitSample
from backend.store import PeriodConflict, Repository, case_id
from backend.workbooks import direct_case, preview_direct


def history(length):
    example = demo_cases()[0]
    base = example.statements[0]
    rows = [base.model_copy(update={"fiscal_year": 2026 - offset, "end_month": 3}) for offset in range(length)]
    return CompanyCase.model_validate({**example.model_dump(exclude={"statements", "sample", "samples"}), "statements": rows})


@pytest.mark.parametrize("length", [2, 3, 5, 7, 10, 15, 61])
def test_dynamic_complete_history(length):
    result = analyze(history(length))
    years = [period["year"] for period in result["periods"]]
    assert years == list(range(2027 - length, 2027))
    assert sum(period["beneish"]["score"] is not None for period in result["periods"]) == length - 1
    assert all(period["signals"][0]["value"] is not None for period in result["periods"])


def test_gaps_currencies_reporting_bases_and_window_boundary():
    case = history(5)
    rows = case.statements
    changed = rows[3].model_copy(update={"end_month": 12, "restated": True})
    other = rows[1].model_copy(update={"basis": "Standalone"})
    dollars = rows[1].model_copy(update={"currency": "USD"})
    case = case.model_copy(update={"statements": [rows[0], rows[1], changed, rows[4], other, dollars]})
    result = analyze(case)
    by_year = {period["year"]: period for period in result["periods"]}
    assert by_year[2025]["prior_year"] is None
    assert by_year[2023]["prior_year"] is None
    assert "restated" in " ".join(by_year[2023]["warnings"])
    assert analyze(case, start=2026, end=2026)["periods"][0]["prior_year"] == 2025
    assert analyze(case, series="Consolidated:USD")["periods"][0]["prior_year"] is None
    with pytest.raises(ValueError, match="once per reporting"):
        CompanyCase.model_validate({**case.model_dump(), "statements": [rows[0], rows[0]]})


def test_incomplete_fields_and_reconciliation_are_explicit():
    case = history(2)
    recent = case.statements[0]
    recent = recent.model_copy(update={"amounts": {**recent.amounts, "total_liabilities_equity": 200,
                                                   "receivables": None, "opening_cash": 15, "cash_change": 10, "closing_cash": 33}})
    result = analyze(case.model_copy(update={"statements": [recent, case.statements[1]]}))["periods"][-1]
    assert result["beneish"]["score"] is None
    assert "Net trade receivables" in result["beneish"]["indices"][0]["unavailable_reason"]
    assert any("Assets versus liabilities" in warning for warning in result["warnings"])
    assert any("Opening cash" in warning for warning in result["warnings"])


def workbook(sheets):
    book = Workbook()
    for index, (title, rows) in enumerate(sheets.items()):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = title
        for row in rows:
            sheet.append(row)
    blob = io.BytesIO()
    book.save(blob)
    return blob.getvalue()


def config(blocks, periods=None):
    return {"company": "Example Holdings", "symbol": "EXAMPLE", "universe": "Listed", "sector": "Services",
            "blocks": [{"id": item["id"], "basis": item["basis"] or "Consolidated",
                        "currency": item["currency"] or "INR", "unit": item["unit"] or "crores", "mapping": item["mapping"],
                        "periods": periods if periods is not None else [period["position"] for period in item["periods"]]}
                       for item in blocks]}


def test_annual_headers_and_multi_block_screener_style():
    assert period_info("FY 2024-25") == (2025, None, False)
    assert period_info("Mar 25 (Restated)") == (2025, 3, True)
    assert period_info("FY24") == (2024, None, False)
    data = workbook({"Data Sheet": [
        ["Company Name", "Example Holdings"], ["Profit and loss"], ["Figures in INR crores"],
        ["Report Date", "Mar 2024", "Mar 2025", "TTM"], ["Sales", 100, 120, 200], ["Net profit", 10, 12, 94],
        ["Other Expenses", 2, 3, 4], ["Balance Sheet"], ["Figures in INR crores"],
        ["Report Date", "Mar 2024", "Mar 2025"], ["Total Assets", 300, 350], ["Trade Receivables", 15, 20],
        ["Cash Flow"], ["Figures in INR crores"], ["Report Date", "Mar 2024", "Mar 2025"],
        ["Cash from Operating Activity", 11, 15],
    ]})
    files = [(data, "screener-format.xlsx")]
    found = preview_direct(files)
    assert [block["kind"] for block in found] == ["Profit and loss", "Balance sheet", "Cash flow"]
    assert found[0]["company"] == "Example Holdings"
    assert "sga" not in found[0]["mapping"]
    case = direct_case(files, json.dumps(config(found)))
    recent = next(row for row in case.statements if row.fiscal_year == 2025)
    assert recent.amounts == {"revenue": 120, "profit": 12, "receivables": 20, "total_assets": 350, "operating_cash_flow": 15}
    assert recent.provenance["operating_cash_flow"].cell == "C16"


def test_vertical_sheet_normalizes_units_and_preserves_source_labels():
    data = workbook({"Standalone P&L": [
        ["Figures in USD millions"], ["Fiscal Year", "Net Sales", "PAT (USD thousands)", "Interest expense"],
        [2023, 100, "(100)", "--"], [2024, 125, 300, 8], ["TTM", 140, 400, 10],
    ]})
    files = [(data, "import.xlsx")]
    blocks = preview_direct(files)
    assert blocks[0]["orientation"] == "years_in_rows"
    assert [period["year"] for period in blocks[0]["periods"]] == [2023, 2024]
    case = direct_case(files, json.dumps(config(blocks)))
    earlier, recent = case.statements
    assert earlier.amounts["finance_cost"] is None
    assert earlier.amounts["profit"] == pytest.approx(-.01)
    assert recent.amounts["revenue"] == pytest.approx(12.5)
    assert recent.series == "Standalone:USD"
    assert recent.provenance["profit"].label == "PAT (USD thousands)"
    assert recent.provenance["profit"].unit == "thousands"
    assert "normalized" in " ".join(recent.warnings)


def test_period_labels_preserve_separate_currencies_and_annual_units():
    data = workbook({"Consolidated": [[None, "FY 2023 (INR lakhs)", "FY 2024 (INR crores)", "FY 2025 (USD millions)"],
                                      ["Net Sales", 200, 3, 50]]})
    files = [(data, "multi-scale.xlsx")]
    found = preview_direct(files)
    case = direct_case(files, json.dumps(config(found)))
    assert [row.amounts["revenue"] for row in case.statements] == [2, 3, 5]
    assert len(analyze(case, series="Consolidated:INR")["periods"]) == 2
    assert analyze(case, series="Consolidated:USD")["periods"][0]["prior_year"] is None


def test_annual_rows_with_unknown_labels_can_be_mapped_in_original_workbook():
    data = workbook({"Finances": [["Fiscal Year", "Unfamiliar revenue label"], [2023, 7], [2024, 10]]})
    files = [(data, "custom.xlsx")]
    found = preview_direct(files)
    assert len(found) == 1 and found[0]["mapping"] == {}
    reviewed = config(found)
    reviewed["blocks"][0]["mapping"] = {"revenue": 1}
    case = direct_case(files, json.dumps(reviewed))
    assert case.statements[-1].provenance["revenue"].cell == "B3"


def test_import_requires_resolving_duplicate_annual_labels_and_declared_metadata():
    data = workbook({"Consolidated": [["Figures in INR crores"], ["Indicator", "Mar 25", "Mar 25 (Restated)"], ["Net Sales", 100, 120]]})
    files = [(data, "data.xlsx")]
    found = preview_direct(files)
    with pytest.raises(ValueError, match="Duplicate fiscal years"):
        direct_case(files, json.dumps(config(found)))
    selected = config(found, [2])
    result = direct_case(files, json.dumps(selected)).statements[0]
    assert result.restated and result.amounts["revenue"] == 120
    selected["blocks"][0]["currency"] = "USD"
    with pytest.raises(ValueError, match="declared metadata"):
        direct_case(files, json.dumps(selected))


def test_moneycontrol_originals_and_duplicate_downloads():
    sample_dir = Path("references/sample_imports")
    paths = sorted(sample_dir.glob("*.xlsx"))
    if not paths:
        pytest.skip("Private example files are excluded from Git")
    batches = {}
    for path in paths:
        batches.setdefault(path.name.split("-")[0], []).append((path.read_bytes(), path.name))
    expected = {"colgate": (23, 6), "itc": (23, 23), "meesho": (4, 4), "tcs": (23, 23)}
    for name, files in batches.items():
        blocks = preview_direct(files)
        assert {block["kind"] for block in blocks} == {"Profit and loss", "Balance sheet", "Cash flow"}
        assert not any("Growth" in block["sheet"] for block in blocks)
        assert all(block["currency"] is None for block in blocks)
        case = direct_case(files, json.dumps(config(blocks)))
        if name in expected:
            assert (len(analyze(case, series="Standalone:INR")["periods"]),
                    len(analyze(case, series="Consolidated:INR")["periods"])) == expected[name]
        for row in case.statements:
            assert row.provenance["revenue"].label == "Revenue From Operations [Net]"
            assert row.provenance["operating_cash_flow"].cell.endswith("3")
        if name == "tcs":
            recent = next(row for row in case.statements if row.fiscal_year == 2026 and row.basis == "Consolidated")
            assert recent.amounts["operating_cash_flow"] == 52094
            assert recent.provenance["operating_cash_flow"].cell == "B3"


def test_existing_sqlite_row_is_read_and_revised_transactionally(tmp_path):
    path = tmp_path / "history.sqlite3"
    case = history(3)
    with sqlite3.connect(path) as con:
        con.execute("CREATE TABLE cases (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        payload = case.model_dump(exclude={"samples"})
        for row in payload["statements"]:
            for new_key in ("currency", "end_month", "restated", "provenance", "warnings"):
                row.pop(new_key)
        con.execute("INSERT INTO cases VALUES (?, ?)", (case_id(case), json.dumps(payload)))
    repo = Repository(path)
    assert len(repo.get(case_id(case)).statements) == 3
    with pytest.raises(PeriodConflict):
        changed = case.statements[0].model_copy(update={"amounts": {"revenue": 9999, "profit": None}})
        repo.store([case.model_copy(update={"statements": [changed]})], merge=True)
    repo.store([case.model_copy(update={"statements": [changed]})], merge=True, replace=True)
    revised = repo.get(case_id(case))
    assert revised.statements[0].restated
    assert revised.statements[0].amounts["revenue"] == 9999
    assert revised.statements[0].amounts["profit"] is not None
    standalone = changed.model_copy(update={"basis": "Standalone"})
    old_year = changed.model_copy(update={"fiscal_year": 2002})
    stored = repo.store([case.model_copy(update={"statements": [standalone, old_year]})], merge=True)[0]
    assert len(stored.statements) == 5
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT COUNT(*) FROM period_revisions").fetchone()[0] == 1


def test_annual_and_compatible_pooled_benford_with_range():
    case = history(3)
    values = [float(10 ** (4 * (i + .5) / 100)) for i in range(100)]
    samples = [DigitSample(name=str(year), source="Synthetic", fiscal_year=year, basis="Consolidated", currency="INR",
                           unit="crores", population="Ledger", eligible=True, independent_across_years=True,
                           values=[value * (1 + (year - 2024) / 100) for value in values])
               for year in (2024, 2025, 2026)]
    case = case.model_copy(update={"samples": samples})
    result = analyze(case, start=2025)["digit_history"]
    assert [item["year"] for item in result["annual"]] == [2025, 2026]
    assert result["pooled"]["n"] == 200 and result["pooled"]["p_value"] is not None
    assert result["pool_reason"] is None
    duplicate = samples[0].model_copy(update={"values": samples[1].values})
    assert "identical" in analyze(case.model_copy(update={"samples": [duplicate, samples[1]]}))["digit_history"]["pool_reason"]
    samples[0] = samples[0].model_copy(update={"unit": "lakhs"})
    result = analyze(case)["digit_history"]
    assert result["pooled"] is None and result["pool_reason"]
    assert len(result["annual"]) == 3


def test_web_import_and_full_export_include_cells_and_warnings(tmp_path):
    client = TestClient(create_app(tmp_path / "api.sqlite3"))
    data = workbook({"Standalone": [["Figures in INR lakhs"], ["Indicator", "Mar 23", "Mar 25"], ["Net Sales", 1234, 1500]]})
    files = [("files", ("upload.xlsx", data))]
    preview = client.post("/api/import/workbooks/preview", files=files)
    assert preview.status_code == 200, preview.text
    mapped = client.post("/api/import/workbooks", files=files, data={"mapping": json.dumps(config(preview.json()))})
    assert mapped.status_code == 201, mapped.text
    key = mapped.json()["id"]
    result = client.get(f"/api/cases/{key}?synthetic=false&start=2025")
    assert result.status_code == 200 and len(result.json()["analysis"]["periods"]) == 1
    csv_export = client.get(f"/api/cases/{key}/export/csv?synthetic=false")
    rows = list(csv.DictReader(io.StringIO(csv_export.content.decode("utf-8-sig"))))
    assert any(row["file"] == "upload.xlsx" and row["cell"] == "B3" and row["value"] == "12.34" for row in rows)
    assert any("preceding fiscal year is missing" in row["warning"] for row in rows)
    excel_export = client.get(f"/api/cases/{key}/export/xlsx?synthetic=false&start=2025")
    book = load_workbook(io.BytesIO(excel_export.content), read_only=True, data_only=True)
    records = list(book.active.values)
    assert any("C3" in row for row in records)
    assert not any("B3" in row for row in records)


def test_csv_optional_metadata_normalizes_scales_and_keeps_incompatible_currency(tmp_path):
    client = TestClient(create_app(tmp_path / "legacy.csv.sqlite3"))
    raw = ("symbol,company,universe,sector,fiscal_year,basis,source,currency,unit,revenue\n"
           "A,Example,Listed,Services,2024,Consolidated,Filing,INR,lakhs,200\n"
           "A,Example,Listed,Services,2025,Consolidated,Filing,USD,millions,50\n")
    upload = client.post("/api/import/csv", files={"file": ("annual.csv", raw)})
    assert upload.status_code == 201, upload.text
    data = client.get("/api/cases/Listed:A?synthetic=false").json()
    assert {series["currency"] for series in data["series"]} == {"INR", "USD"}
    assert data["analysis"]["periods"][0]["prior_year"] is None
    assert data["case"]["statements"][0]["amounts"]["revenue"] == 2
    assert data["case"]["statements"][0]["provenance"]["revenue"]["label"] == "revenue"


def test_annual_digit_routes_and_range_scopes(tmp_path):
    client = TestClient(create_app(tmp_path / "digit.sqlite3"))
    saved = history(3)
    assert client.post("/api/cases", json=saved.model_dump()).status_code == 201
    key = case_id(saved)
    for year in (2025, 2026):
        sample = {"name": f"FY{year}", "source": "Test ledger", "eligible": True, "fiscal_year": year,
                  "basis": "Consolidated", "currency": "INR", "unit": "crores", "population": "Ledger",
                  "independent_across_years": "true"}
        values = [10 ** (i % 5) * (7.1 if year == 2025 else 7.2) for i in range(50)]
        if year == 2025:
            response = client.put(f"/api/cases/{key}/digits", json={**sample, "values": values})
        else:
            response = client.post(f"/api/cases/{key}/digits/import", data={**sample, "eligible": "true"},
                                   files={"file": ("sample.csv", "amount\n" + "\n".join(map(str, values)))})
        assert response.status_code == 200, response.text
    base = f"/api/cases/{key}/digits/history?synthetic=false&series=Consolidated:INR"
    assert client.get(base).json()["pooled"]["n"] == 100
    range_result = client.get(base + "&start=2026").json()
    assert range_result["years"] == [2026] and range_result["pooled"] is None
