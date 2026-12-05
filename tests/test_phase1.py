import io
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend.analysis import BENFORD_P, COEFFICIENTS, analyze, analyze_digits
from backend.demo import demo_cases
from backend.main import create_app
from backend.models import DigitSample, Statement


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "cases.sqlite3"))


def test_three_year_demo_and_original_review_score():
    result = analyze(demo_cases()[0])
    assert [item["year"] for item in result["periods"]] == [2024, 2025, 2026]
    first, prior, latest = result["periods"]
    assert first["beneish"]["score"] is None
    assert prior["beneish"]["score"] is not None
    assert latest["review_score"] == 100
    assert list(COEFFICIENTS) == [item["id"] for item in latest["beneish"]["indices"]]
    assert latest["beneish"]["score"] == pytest.approx(-4.840 + sum(index["contribution"] for index in latest["beneish"]["indices"]))


def test_missing_data_and_basis_changes_do_not_become_zero_or_cross_year():
    case = demo_cases()[0]
    latest = case.statements[0]
    statements = [latest.model_copy(update={"amounts": {**latest.amounts, "continuing_profit": None}}), *case.statements[1:]]
    period = analyze(case.model_copy(update={"statements": statements}))["periods"][-1]
    assert period["beneish"]["score"] is None
    assert period["beneish"]["indices"][-1]["value"] is None
    assert "Profit from continuing operations" in period["beneish"]["indices"][-1]["unavailable_reason"]
    statements[1] = statements[1].model_copy(update={"basis": "Standalone"})
    result = analyze(case.model_copy(update={"statements": statements}))
    assert result["diagnostics"] and result["periods"][-1]["prior_year"] is None
    assert result["periods"][-1]["coverage"] == 2


def test_threshold_equalities_and_signed_cash_flow():
    from backend.analysis import analyze_period
    row = Statement(fiscal_year=2026, basis="Standalone", source="Test filing", amounts={
        "total_assets": 100, "debt": 55, "profit": 100, "operating_cash_flow": 70
    })
    compared = analyze_period(row, None)
    assert not any(item["flagged"] for item in compared["signals"])
    negative_cash = row.model_copy(update={"amounts": {**row.amounts, "operating_cash_flow": -5}})
    assert analyze_period(negative_cash, None)["signals"][0]["value"] == -.05


def test_discrete_benford_detects_deviation_and_handles_signed_decimals():
    sample = DigitSample(name="Numeric population", source="Synthetic", eligible=True,
                         values=[(-1 if i % 2 else 1) * 2.1 * 10 ** (i % 5 - 2) for i in range(90)] + [0, None])
    result = analyze_digits(sample)
    assert result["n"] == 90 and result["excluded"] == 2
    assert result["digits"][1]["count"] == 90
    assert result["suitable"] and result["flagged"] and result["p_value"] <= .05
    assert result["trials"] == 30000
    assert sum(digit["expected"] for digit in result["digits"]) == pytest.approx(1)


def test_well_fitting_and_unsuitable_benford_populations():
    amounts = [float(10 ** (4 * (i + .5) / 1000)) for i in range(1000)]
    suitable = DigitSample(name="Even logs", source="Synthetic", eligible=True, values=amounts)
    result = analyze_digits(suitable)
    assert result["p_value"] > .05 and not result["flagged"]
    assert np.isclose(BENFORD_P[0], np.log10(2))
    for changes in ({"eligible": False}, {"values": [99] * 120}, {"values": amounts[:20]}, {"values": [0, None]}):
        invalid = analyze_digits(suitable.model_copy(update=changes))
        assert invalid["reasons"] and invalid["p_value"] is None and invalid["flagged"] is None
    assert analyze_digits(suitable.model_copy(update={"values": [0, None]}))["statistic"] is None


def test_csv_template_roundtrip_old_headers_and_validation(client):
    template = client.get("/api/templates/financials.csv")
    assert template.status_code == 200
    uploaded = client.post("/api/import/csv", files={"file": ("financials.csv", template.content, "text/csv")})
    assert uploaded.status_code == 201, uploaded.text
    result = uploaded.json()[0]
    assert result["m_score"] is not None and result["source"].startswith("Synthetic teaching data")
    assert client.get("/api/cases?synthetic=false").json()[0]["id"] == result["id"]
    legacy = ("symbol,company,universe,sector,fiscal_year,basis,source,revenue,profit,operating_cash_flow,receivables,inventory,cost_of_sales,total_assets,debt\n"
              'OLD,Old Demo,Listed,Industry,2026,Consolidated,"Annual report, notes",100,10,1,40,20,55,110,80\n')
    assert client.post("/api/import/csv", files={"file": ("legacy.csv", legacy)}).status_code == 201
    broken = legacy + legacy.splitlines()[1] + "\n"
    assert client.post("/api/import/csv", files={"file": ("duplicate.csv", broken)}).status_code == 422
    assert client.post("/api/import/csv", files={"file": ("len.csv", legacy.replace(",110,80", ",110,80,0"))}).status_code == 422
    assert client.post("/api/import/csv", files={"file": ("long.csv", b"x" * 5_000_001)}).status_code == 413


def test_manual_case_and_digit_sample_persist_in_sqlite(tmp_path):
    filename = tmp_path / "persistence.sqlite3"
    first = TestClient(create_app(filename))
    case = demo_cases()[1].model_dump(exclude={"sample"})
    key = f'{case["universe"]}:{case["symbol"]}'
    response = first.post("/api/cases", json=case)
    assert response.status_code == 201, response.text
    uploaded = first.post(f"/api/cases/{key}/digits/import", data={"name": "Cash postings", "source": "Test ledger", "eligible": "true"},
                          files={"file": ("digit.csv", "amount\n42\n-0.003\n0\n")})
    assert uploaded.status_code == 200, uploaded.text
    second = TestClient(create_app(filename))
    saved = second.get(f"/api/cases/{key}?synthetic=false").json()
    assert len(saved["case"]["statements"]) == 3
    assert saved["analysis"]["benford"]["n"] == 2
    assert saved["analysis"]["benford"]["p_value"] is None
    assert second.get("/api/brief").status_code == 404


def test_excel_template_column_mapping_and_digits_workbook(client):
    response = client.get("/api/templates/financials.xlsx")
    assert response.status_code == 200
    files = {"file": ("template.xlsx", response.content)}
    preview = client.post("/api/import/excel/preview", files=files)
    assert preview.status_code == 200, preview.text
    mapped = {"layout": "table", "sheet": "Financials", "header_row": 1,
              "columns": {value: index for index, value in enumerate(preview.json()["headers"])}}
    imported = client.post("/api/import/excel", data={"mapping": json.dumps(mapped)}, files=files)
    assert imported.status_code == 201, imported.text
    assert imported.json()[0]["m_score"] is not None
    sample_book = Workbook()
    sample_book.active.title = "Ledger"
    sample_book.active.append(["Document", "Amount"])
    sample_book.active.append(["A", 100])
    sample_book.active.append(["B", "0.0025"])
    stream = io.BytesIO()
    sample_book.save(stream)
    key = imported.json()[0]["id"]
    result = client.post(f"/api/cases/{key}/digits/import", files={"file": ("sample.xlsx", stream.getvalue())},
                         data={"name": "Ledger", "source": "Test", "sheet": "Ledger", "column": "2", "first_row": "2"})
    assert result.status_code == 200, result.text
    assert result.json()["analysis"]["benford"]["n"] == 2


def test_excel_wide_mapping_keeps_empty_and_uncached_cells_missing(client):
    workbook = Workbook()
    workbook.active.title = "P&L"
    workbook.active.append(["Indicator", "Mar 26", "Mar 25", "Mar 24"])
    workbook.active.append(["NOR", 150, 130, 100])
    workbook.active.append(["COGS", "=1+2", None, 50])
    stream = io.BytesIO()
    workbook.save(stream)
    data = {"layout": "statements", "company": "Mapping test", "symbol": "MAP", "universe": "IPO", "sector": "Industrials",
            "field_rows": {"revenue": {"sheet": "P&L", "row": 2}, "cost_of_sales": {"sheet": "P&L", "row": 3}},
            "periods": [{"fiscal_year": year, "basis": "Standalone", "source": f"FY{year}", "columns": {"P&L": column}}
                        for year, column in zip((2026, 2025, 2024), (2, 3, 4))]}
    response = client.post("/api/import/excel", files={"file": ("wide.xlsx", stream.getvalue())}, data={"mapping": json.dumps(data)})
    assert response.status_code == 201, response.text
    saved = client.get("/api/cases/IPO:MAP?synthetic=false").json()
    amounts = {entry["fiscal_year"]: entry["amounts"] for entry in saved["case"]["statements"]}
    assert amounts[2026] == {"revenue": 150, "cost_of_sales": None}
    assert amounts[2024]["cost_of_sales"] == 50
    assert saved["analysis"]["periods"][-1]["beneish"]["score"] is None
