from pathlib import Path

import pytest
from openpyxl import load_workbook

from backend.analysis import analyze, analyze_digits, metrics
from backend.imports import excel_cases
from backend.models import DigitSample

REFERENCES = Path("references")
ASSIGNMENTS = [REFERENCES / f"FAL Assignment {index}_Group MMSS.xlsx" for index in (1, 2, 3)]
PNL = "Eicher Motors PnL"
BS = "Eicher Motors Bal Sheet"
CF = "Eicher Motors Cash Flow"
ROWS = {
    "revenue": (PNL, 5), "profit": (PNL, 30), "continuing_profit": (PNL, 29),
    "reported_pbt": (PNL, 21), "tax_expense": (PNL, 27), "depreciation": (PNL, 16),
    "finance_cost": (PNL, 15), "sga": (PNL, 17), "total_expenses": (PNL, 18),
    "long_term_debt": (BS, 11), "short_term_debt": (BS, 17), "trade_payables": (BS, 18),
    "current_liabilities": (BS, 21), "ppe": (BS, 25), "intangibles": (BS, 26),
    "cwip": (BS, 27), "noncurrent_investments": (BS, 29), "inventory": (BS, 36), "receivables": (BS, 37),
    "current_assets": (BS, 41), "total_assets": (BS, 42), "operating_cash_flow": (CF, 3),
}


def load_case(path):
    import json

    mapping = {
        "layout": "statements", "company": "Coursework verification case", "symbol": "REFERENCE", "universe": "Listed", "sector": "Automotive",
        "periods": [{"fiscal_year": year, "basis": "Consolidated", "source": path.name,
                     "columns": {sheet: column for sheet in (PNL, BS, CF)}} for year, column in zip((2026, 2025, 2024), (2, 3, 4))],
        "field_rows": {field: {"sheet": answer[0], "row": answer[1]} for field, answer in ROWS.items()}
    }
    return excel_cases(path.read_bytes(), path.name, json.dumps(mapping))[0]


@pytest.mark.skipif(not ASSIGNMENTS[2].exists(), reason="Local FAL workbook is intentionally excluded from Git")
def test_assignment_3_all_indices_and_both_beneish_scores():
    path = ASSIGNMENTS[2]
    workbook = load_workbook(path, data_only=True)
    sheet = workbook["Beneish M Score"]
    analysis = analyze(load_case(path))
    assert analysis["periods"][0]["beneish"]["score"] is None
    for period, offset in zip(analysis["periods"][1:], (73, 0)):
        result = period["beneish"]
        assert result["score"] == pytest.approx(sheet.cell(70 + offset, 2).value, abs=1e-12)
        assert result["flagged"] is False
        for item, raw_row in zip(result["indices"], (5, 10, 15, 20, 25, 30, 35, 40)):
            assert item["value"] == pytest.approx(sheet.cell(raw_row + offset, 7).value, abs=1e-12)
            assert item["contribution"] == pytest.approx(sheet.cell(raw_row + 2 + offset, 2).value, abs=1e-12)
    workbook.close()


@pytest.mark.skipif(not ASSIGNMENTS[2].exists(), reason="Local FAL workbook is intentionally excluded from Git")
@pytest.mark.parametrize("first,last,count_start,n_row,d_row,cutoff_row", [
    (8, 42, 46, 55, 57, 58), (66, 91, 95, 104, 106, 107), (115, 123, 127, 136, 138, 139),
])
def test_assignment_3_benford_counts_and_workbook_statistic(first, last, count_start, n_row, d_row, cutoff_row):
    workbook = load_workbook(ASSIGNMENTS[2], data_only=True)
    sheet = workbook["BenFord Analysis"]
    values = [cell.value for row in sheet.iter_rows(min_row=first, max_row=last, min_col=2, max_col=4) for cell in row]
    result = analyze_digits(DigitSample(name="Coursework comparator", source=ASSIGNMENTS[2].name, values=values))
    assert result["n"] == sheet.cell(n_row, 3).value
    assert result["coursework_counts"] == [sheet.cell(row, 3).value for row in range(count_start, count_start + 9)]
    if n_row == 55:
        assert [digit["count"] for digit in result["digits"][:2]] == [29, 34]  # 1999.26 starts with 1 without rounding.
    assert result["coursework_d"] == pytest.approx(sheet.cell(d_row, 4).value / 100)
    assert result["coursework_cutoff"] == pytest.approx(sheet.cell(cutoff_row, 4).value / 100)
    assert result["p_value"] is None  # Financial-statement aggregates were not attested as independent.
    if n_row == 104:
        assert result["coursework_d"] < result["coursework_cutoff"]  # The workbook's text contradicts its rule.
    workbook.close()


@pytest.mark.skipif(not ASSIGNMENTS[1].exists(), reason="Local FAL workbook is intentionally excluded from Git")
def test_assignment_2_working_capital_cash_and_leverage():
    path = ASSIGNMENTS[1]
    workbook = load_workbook(path, data_only=True)
    sheet = workbook["Financial Statement Analysis"]
    latest = analyze(load_case(path))["periods"][-1]
    actual = {item["id"]: item["value"] for item in latest["supplementary"]}
    for key, row in {
        "DR": 154, "DI": 163, "DP": 172, "CFO_CAPEX": 433, "CFO_DEBT": 442,
        "CFO_CL": 451, "A2_CFO": 460, "DOL": 526, "DFL": 535,
    }.items():
        assert actual[key] == pytest.approx(sheet.cell(row, 4).value)
    assert actual["FAL_CFO"] != pytest.approx(actual["A2_CFO"])
    workbook.close()


@pytest.mark.skipif(not ASSIGNMENTS[0].exists(), reason="Local FAL workbook is intentionally excluded from Git")
def test_assignment_1_gross_margin_before_da():
    path = ASSIGNMENTS[0]
    workbook = load_workbook(path, data_only=True)
    sheet = workbook["Eicher Motors ROE and ROC"]
    from backend.models import Statement
    for column, year in enumerate((2026, 2025, 2024), 2):
        statement = Statement(fiscal_year=year, basis="Consolidated", source=path.name, amounts={
            key: workbook[book].cell(row, column).value for key, (book, row) in ROWS.items() if book != CF
        })
        data = metrics(statement)
        assert data["cost_of_sales"] - data["depreciation"] == pytest.approx(sheet.cell(5, column).value)
        from backend.analysis import analyze_period
        observed = next(item["value"] for item in analyze_period(statement, None)["supplementary"] if item["id"] == "GPBDA")
        assert observed == pytest.approx(sheet.cell(7, column).value)
    workbook.close()
