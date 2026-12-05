import csv
import io
import json

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from backend.analysis import analyze, analyze_digits, analyze_period
from backend.main import create_app
from backend.models import CompanyCase, DigitSample, Statement


def year(fy=2026, **amounts):
    return Statement(fiscal_year=fy, basis="Standalone", end_month=3, source="Synthetic fixture", amounts={
        "total_assets": 100, "current_assets": 35, "current_liabilities": 20, "noncurrent_liabilities": 10,
        "ppe": 15, "intangibles": 2, "cwip": 1, "noncurrent_investments": 5, "inventory": 5,
        "revenue": 80, "receivables": 10, "cost_of_sales": 40, "sga": 20, "depreciation": 4,
        "long_term_debt": 5, "short_term_debt": 2, "profit": 10, "continuing_profit": 9,
        "operating_cash_flow": 6, "retained_earnings": 5, "reported_ebit": 10, "equity": 42, **amounts,
    })


def case(*rows, company_type="nonfinancial_nonmanufacturing"):
    return CompanyCase(company="Synthetic edge cases", symbol="EDGE", universe="Listed", statements=list(rows),
                       company_type=company_type, altman_variant="nonmanufacturing")


def metrics(period):
    return {item["id"]: item for item in period["signals"] + period["supplementary"]}


@pytest.mark.parametrize("pat,cfo,code", [
    (0, 5, "zero_denominator"), (0, 0, "indeterminate"), (-3, 2, "negative_denominator"),
    (None, 3, "missing_inputs"), (5e-324, 9, "non_finite"),
])
def test_cash_conversion_reports_exact_failure_without_suppressing_other_indicators(pat, cfo, code):
    result = metrics(analyze_period(year(profit=pat, operating_cash_flow=cfo), year(2025)))
    assert result["CASH"]["value"] is None and result["CASH"]["reason_code"] == code
    assert result["CASH"]["unavailable_reason"]
    assert result["FAL_CFO"]["unavailable_reason"] == result["CASH"]["unavailable_reason"]
    assert result["LEV"]["value"] == pytest.approx(.07)
    assert result["WC"]["value"] == 15


def test_zero_signed_and_large_finite_values_stay_numeric():
    values = metrics(analyze_period(year(operating_cash_flow=0, current_assets=0, inventory=0), year(2025)))
    assert values["CASH"]["value"] == 0 and values["CASH"]["reason_code"] is None
    assert values["DI"]["value"] == 0 and values["WC"]["value"] == -20
    assert values["INV_GROWTH"]["value"] == -1
    negative = metrics(analyze_period(year(operating_cash_flow=-2), year(2025)))
    assert negative["CASH"]["value"] == -.2
    large = metrics(analyze_period(year(profit=1e-308, operating_cash_flow=1), year(2025)))
    assert large["CASH"]["value"] == pytest.approx(1e308)
    assert large["CASH"]["reason_code"] is None


def test_signed_operating_leverage_keeps_negative_growth_denominators():
    current = year(revenue=40, total_expenses=30, finance_cost=2)
    previous = year(2025, revenue=80, total_expenses=60, finance_cost=4)
    values = metrics(analyze_period(current, previous))
    assert values["SALES_GROWTH"]["value"] == -.5
    assert values["DOL"]["value"] == 1


def test_models_keep_valid_components_and_distinguish_periods_and_applicability():
    current, prior = year(receivables=0, retained_earnings=None), year(2025, receivables=0)
    result = analyze(case(prior, current))["periods"][-1]
    beneish, altman = result["beneish"], result["altman"]
    assert beneish["reason_code"] == altman["reason_code"] == "incomplete_components"
    assert beneish["score"] is None and altman["score"] is None
    assert beneish["indices"][0]["reason_code"] == "indeterminate"
    assert beneish["indices"][1]["value"] == 1
    assert altman["components"][1]["reason_code"] == "missing_inputs"
    assert altman["components"][0]["value"] == .15
    bad_prior = prior.model_copy(update={"end_month": 12})
    result = analyze_period(current, bad_prior)
    assert result["beneish"]["reason_code"] == "incompatible_periods"
    assert result["beneish"]["indices"][0]["reason_code"] == "incompatible_periods"
    assert result["beneish"]["indices"][-1]["value"] == .03
    assert metrics(result)["ACC"]["reason_code"] == "incompatible_periods"
    assert metrics(result)["CASH"]["value"] == .6
    ineligible = analyze(case(prior, current, company_type="financial"))["periods"][-1]
    assert ineligible["beneish"]["reason_code"] == ineligible["altman"]["reason_code"] == "not_applicable"


def test_overflow_in_weighted_components_keeps_representable_ratios():
    row = year(total_assets=1e-308, reported_ebit=1, operating_cash_flow=0, continuing_profit=1,
               current_assets=0, current_liabilities=0, retained_earnings=0, long_term_debt=0)
    result = analyze(case(row, year(2025)))["periods"][-1]
    for model, component in ((result["beneish"], result["beneish"]["indices"][-1]),
                             (result["altman"], result["altman"]["components"][2])):
        assert component["value"] == pytest.approx(1e308)
        assert component["contribution"] is None and component["contribution_reason_code"] == "non_finite"
        assert model["score"] is None and model["reason_code"] == "non_finite"
    json.dumps(result, allow_nan=False)


def test_non_finite_sources_roundtrip_and_export_null_with_reasons(tmp_path):
    client = TestClient(create_app(tmp_path / "edge.sqlite3"))
    payload = case(year(), year(2025)).model_dump(mode="json")
    payload["statements"][0]["amounts"].update(profit=float("nan"), continuing_profit=float("inf"),
                                              operating_cash_flow=float("-inf"), inventory="1e999")
    response = client.post("/api/cases", content=json.dumps(payload), headers={"Content-Type": "application/json"})
    assert response.status_code == 201, response.text
    route = "/api/cases/Listed:EDGE"
    detail = client.get(route, params={"synthetic": False}).json()
    current = detail["analysis"]["periods"][-1]
    assert current["pat"] is None and current["cfo"] is None
    assert current["beneish"]["reason_code"] == "non_finite"
    assert metrics(current)["INV"]["reason_code"] == "non_finite"
    assert metrics(current)["WC"]["value"] == 15
    assert detail["case"]["statements"][0]["amounts"]["profit"] is None
    json.dumps(detail, allow_nan=False)
    for fmt in ("csv", "xlsx"):
        exported = client.get(f"{route}/export/{fmt}", params={"synthetic": False, "start": 2026})
        assert exported.status_code == 200, exported.text
        if fmt == "csv":
            records = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
        else:
            book = load_workbook(io.BytesIO(exported.content), read_only=True, data_only=True)
            rows = book.active.values
            columns = next(rows)
            records = [dict(zip(columns, row)) for row in rows]
            book.close()
        cash = next(record for record in records if record["id"] == "CASH")
        assert cash["value"] in ("", None)
        assert cash["reason_code"] == "non_finite" and "Non-finite" in cash["warning"]


def test_benford_empty_and_non_finite_samples_have_distinct_ks_reasons():
    sample = DigitSample(name="Synthetic edge case", source="Synthetic", values=[None, 0], eligible=True)
    empty = analyze_digits(sample)
    assert empty["n"] == 0 and empty["statistic_reason_code"] == "no_observations"
    assert all(row["observed"] is None and row["count"] == 0 for row in empty["digits"])
    contaminated = DigitSample(name=sample.name, source=sample.source, eligible=True,
                               values=[float("nan"), float("inf"), float("-inf"), *([1, -10, 1000] * 15)])
    report = analyze_digits(contaminated)
    assert report["n"] == 45 and report["non_finite_excluded"] == 3
    assert report["statistic"] is not None and report["statistic_reason_code"] is None
    assert report["p_value"] is None and report["reason_code"] == "non_finite"
    json.dumps(report, allow_nan=False)


def financial_context(current, previous=None, sector="Unknown", company_type="nonfinancial_nonmanufacturing"):
    issuer = case(*([previous, current] if previous else [current]), company_type=company_type)
    issuer.sector = sector
    period = analyze(issuer)["periods"][-1]
    return period, {entry["code"]: entry for entry in period["interpretations"]}


def test_reported_zero_borrowings_keep_undefined_coverage_and_separate_favourable_context():
    current = year(long_term_debt=0, short_term_debt=0, finance_cost=0)
    period, findings = financial_context(current)
    values = metrics(period)
    for key in ("CFO_LTB", "CFO_DEBT"):
        assert values[key]["value"] is None and values[key]["reason_code"] == "zero_denominator"
        assert values[key]["flagged"] is None
    assert values["LEV"]["value"] == 0 and values["LEV"]["flagged"] is False
    assert findings["zero_long_term_borrowings"]["tone"] == findings["zero_total_debt"]["tone"] == "potentially_favourable"
    assert "based on the reported short- and long-term amounts" in findings["zero_total_debt"]["message"]
    assert findings["zero_finance_cost"]["tone"] == "context"

    period, findings = financial_context(current.model_copy(update={"amounts": {**current.amounts, "operating_cash_flow": 0}}))
    assert metrics(period)["CFO_LTB"]["reason_code"] == "indeterminate"
    assert findings["zero_long_term_borrowings"]["tone"] == "potentially_favourable"


def test_missing_borrowings_do_not_imply_zero_and_reported_total_is_distinguished():
    current = year(long_term_debt=None, short_term_debt=0, finance_cost=None)
    period, findings = financial_context(current)
    assert not findings
    assert metrics(period)["CFO_LTB"]["reason_code"] == metrics(period)["CFO_DEBT"]["reason_code"] == "missing_inputs"
    period, findings = financial_context(year(long_term_debt=None, short_term_debt=None, debt=0))
    assert "reported as zero" in findings["zero_total_debt"]["message"]
    assert "zero_long_term_borrowings" not in findings
    assert metrics(period)["CFO_LTB"]["reason_code"] == "missing_inputs"


@pytest.mark.parametrize("amounts,sector,expected_tone", [
    ({"short_term_debt": 4}, "Software", "context"),
    ({"short_term_debt": 4, "debt": 0}, "Software", "review"),
    ({"short_term_debt": 0, "operating_cash_flow": -5}, "Software", "context"),
    ({"short_term_debt": 0}, "Banking", "context"),
])
def test_funding_context_considers_liquidity_other_borrowings_and_financial_sectors(amounts, sector, expected_tone):
    _, findings = financial_context(year(long_term_debt=0, finance_cost=0, **amounts), sector=sector)
    assert findings["zero_long_term_borrowings"]["tone"] == expected_tone
    if amounts["short_term_debt"] > 0:
        assert findings["zero_finance_cost"]["tone"] == "review"


def test_inventory_context_uses_sector_and_comparable_prior_data_without_changing_flags():
    current, previous = year(inventory=0), year(2025, inventory=0)
    services, service_notes = financial_context(current, previous, "IT Services")
    retail, retail_notes = financial_context(current, previous, "Retail")
    assert service_notes["zero_inventory"]["tone"] == "context"
    assert retail_notes["zero_inventory"]["tone"] == "review"
    for key in ("review_score", "coverage", "flag_count", "signals", "beneish"):
        assert services[key] == retail[key]
    resumed, findings = financial_context(year(inventory=7), previous, "Retail")
    assert findings["zero_prior_inventory"]["tone"] == "context"
    assert metrics(resumed)["INV_GROWTH"]["reason_code"] == "zero_denominator"
    incompatible = previous.model_copy(update={"end_month": 12})
    assert "zero_prior_inventory" not in financial_context(year(inventory=7), incompatible)[1]


def test_zero_revenue_and_pat_and_negative_equity_keep_financial_and_mathematical_status_separate():
    prior = year(2025)
    result, findings = financial_context(year(revenue=0, profit=0, equity=-10, operating_cash_flow=-5), prior)
    assert "comparable prior period" in findings["zero_revenue"]["message"]
    assert "cash outflow" in findings["zero_pat"]["message"]
    assert "liquidity concern" in findings["negative_equity"]["message"]
    values = metrics(result)
    assert values["SALES_GROWTH"]["value"] == -1
    assert values["DR"]["reason_code"] == values["CASH"]["reason_code"] == "zero_denominator"
    assert values["DE"]["reason_code"] == "negative_denominator"
    assert values["CASH"]["flagged"] is None
    assert result["altman"]["components"][3]["value"] == pytest.approx(-10 / 30)
    started, findings = financial_context(year(), year(2025, revenue=0))
    assert "zero_prior_revenue" in findings
    assert metrics(started)["SALES_GROWTH"]["reason_code"] == "zero_denominator"


def test_context_roundtrips_in_api_and_export_as_separate_records(tmp_path):
    client = TestClient(create_app(tmp_path / "context.sqlite3"))
    payload = case(year(long_term_debt=0, short_term_debt=0)).model_dump(mode="json")
    assert client.post("/api/cases", json=payload).status_code == 201
    route = "/api/cases/Listed:EDGE"
    now = client.get(route, params={"synthetic": False}).json()["analysis"]["periods"][-1]
    assert any(item["code"] == "zero_long_term_borrowings" for item in now["interpretations"])
    response = client.get(route + "/export/csv", params={"synthetic": False})
    assert response.status_code == 200
    rows = {row["id"]: row for row in csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))}
    assert rows["CFO_LTB"]["reason_code"] == "zero_denominator"
    context = rows["zero_long_term_borrowings"]
    assert context["record"] == "Financial interpretation"
    assert context["interpretation_tone"] == "potentially_favourable"
    assert context["flagged"] == context["reason_code"] == ""
