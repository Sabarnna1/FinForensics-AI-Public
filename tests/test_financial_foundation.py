"""Synthetic boundary fixtures for sourced inputs and comparable periods."""

from datetime import date
from io import BytesIO, StringIO
from xml.etree import ElementTree
import csv
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pydantic import ValidationError

from backend.analysis import Issue, analyze, analyze_period, comparison_problem, multiply, ratio
from backend.audit import compare_field, revision_report
from backend.demo import demo_cases
from backend.exports import export_case, export_revisions
from backend.imports import csv_cases, excel_cases
from backend.main import create_app
from backend.models import DOCUMENTED_FIELDS, CompanyCase, Statement, normalize_amount, number
from backend.providers import MockProvider, Settings
from backend.store import PeriodConflict, Repository, case_id
from backend.workbooks import DirectMapping, mapped_case, scan_workbooks


def fixture_sheet(rows, title="Standalone"):
    book = Workbook()
    book.active.title = title
    for row in rows:
        book.active.append(row)
    output = BytesIO()
    book.save(output)
    return output.getvalue(), "synthetic.xlsx"


def confirm(blocks, *, unit="crores", choices=None):
    mapping = {"company": "Synthetic foundation", "symbol": "FOUNDATION", "universe": "Listed", "blocks": [
        {"id": b.report["id"], "basis": b.report["basis"] or "Standalone", "currency": b.report["currency"] or "INR",
         "unit": b.report["unit"] or unit, "periods": [p["position"] for p in b.report["periods"]],
         "mapping": choices if choices is not None else b.report["mapping"]} for b in blocks]}
    return mapped_case(blocks, DirectMapping.model_validate(mapping))


def documented(raw, *, unit="crores"):
    return {"raw": raw, "unit": unit, "reference": "Synthetic financial note 8, row 4"}


def test_documented_inputs_are_sparse_typed_sourced_and_calculation_independent():
    case = demo_cases()[0]
    original = case.statements[0]
    assert "documented_inputs" not in original.model_dump()
    assert "fiscal_end" not in original.model_dump()
    inputs = {field: documented(0) for field in DOCUMENTED_FIELDS}
    inputs.update(cash_interest_paid_total=documented("1,200", unit="lakhs"),
                  cash_interest_paid_in_cfo=documented(6), cash_taxes_in_cfo=documented(-2))
    row = Statement.model_validate({**original.model_dump(), "documented_inputs": inputs})
    assert row.documented_inputs["cash_interest_paid_total"].crores == 12
    assert row.documented_inputs["cash_taxes_in_cfo"].raw == -2
    assert row.documented_inputs["contract_assets"].raw == 0
    assert analyze_period(row, case.statements[1]) == analyze_period(original, case.statements[1])
    assert Statement.model_validate_json(row.model_dump_json()) == row
    inputs.update(cash_interest_paid_total=documented(0.29), cash_interest_paid_in_cfo=documented(29, unit="lakhs"))
    assert Statement.model_validate({**original.model_dump(), "documented_inputs": inputs})


@pytest.mark.parametrize("values", [
    {"gross_debt_issuance": documented(3)},
    {"cash_interest_paid_total": documented(-1)},
    {"cash_interest_paid_total": documented("1e-440")},
    {"cash_interest_paid_total": documented("NaN")},
    {"cash_interest_paid_total": {"raw": 0, "unit": "crores", "reference": " "}},
    {"cash_interest_paid_total": documented(100, unit="lakhs"), "cash_interest_paid_in_cfo": documented(2)},
    {"cash_interest_paid_total": documented(100, unit="lakhs"), "cash_interest_paid_in_cfo": documented(1.0000000000001)},
])
def test_optional_evidence_rejects_unsupported_keys_invalid_values_and_unbound_sources(values):
    with pytest.raises(ValidationError):
        Statement(fiscal_year=2026, basis="Standalone", source="Synthetic filing", documented_inputs=values)


def dated(year, start, end, **kwargs):
    return Statement(fiscal_year=year, basis="Standalone", source="Synthetic filing", fiscal_start=start, fiscal_end=end,
                     amounts={"revenue": 100, "operating_cash_flow": 20, "profit": 10}, **kwargs)


def test_comparable_dates_allow_leap_years_and_withhold_short_or_gapped_periods():
    prior = dated(2024, "2023-04-01", "2024-03-31")
    ordinary = dated(2025, "2024-04-01", "2025-03-31")
    short = dated(2025, "2024-07-01", "2025-03-31")
    end_only = dated(2025, None, "2025-03-28")
    assert comparison_problem(ordinary, prior) is None
    assert analyze_period(ordinary, prior)["prior_year"] == 2024
    for changed in (short, end_only):
        assert "unavailable" in comparison_problem(changed, prior)
        assert analyze_period(changed, prior)["prior_year"] is None
    unknown = Statement(fiscal_year=2025, basis="Standalone", source="Synthetic filing", end_month=3)
    assert comparison_problem(unknown, prior) is None
    assert comparison_problem(ordinary.model_copy(update={"currency": "USD"}), prior) is not None
    with pytest.raises(ValidationError, match="closing month"):
        dated(2025, None, "2025-03-31", end_month=12)


def test_numeric_underflow_and_overflow_are_not_explicit_zero():
    with pytest.raises(ValueError, match="too small"):
        number("(1e-400)")
    with pytest.raises(ValueError, match="too small"):
        normalize_amount(5e-324, "units")
    assert number("0.000e-400") == 0
    assert ratio(5e-324, 1e15) == Issue.NUMERICAL_UNDERFLOW
    assert multiply(5e-324, 0.115) == Issue.NUMERICAL_UNDERFLOW
    assert ratio(10, 5e-324) == Issue.NON_FINITE
    assert ratio(5e-12, 1e-12) == 5
    assert ratio(0, 5e-324) == 0
    assert ratio(0, 0) == Issue.INDETERMINATE
    assert ratio(1, -5e-324) == Issue.NEGATIVE_DENOMINATOR


def test_canonical_duplicate_mapping_requires_review():
    rows = [["Indicator", "Mar 2026"], ["Net operating revenue", 100], ["Revenue from operations", 90],
            ["Net profit", 25], ["Interest", 10], ["Other Expenses", 14]]
    blocks = scan_workbooks([fixture_sheet(rows)])
    report = blocks[0].report
    assert report["ambiguous_fields"] == {"revenue": [1, 2]}
    assert set(report["mapping"]) == {"profit"}
    result = confirm(blocks, choices={"revenue": 1, "profit": 3})
    assert result.statements[0].amounts["revenue"] == 100
    assert result.statements[0].provenance["revenue"].cell == "B2"
    with pytest.raises(ValueError, match="source line to at most one"):
        confirm(blocks, choices={"revenue": 1, "profit": 1})


def test_moneycontrol_exact_label_has_one_operand_and_original_provenance():
    rows = [["Indicator", "Mar 2026"], ["Total Assets", 100], ["Total Current Assets", 80],
            ["Total Capital and Liabilities", 100], ["Total Shareholders Funds", 50]]
    blocks = scan_workbooks([fixture_sheet(rows)])
    mapping = blocks[0].report["mapping"]
    assert mapping["owners_equity"] == 4 and "equity" not in mapping
    case = confirm(blocks)
    equity = next(item for item in analyze(case)["periods"][0]["financial_inputs"] if item["field"] == "equity")
    assert equity["value"] == 50 and equity["status"] == "derived" and equity["sources"][0]["cell"] == "B5"


def test_source_to_canonical_units_and_unrounded_dsri():
    rows = [["Particulars", "Mar 2025", "Mar 2026"], ["Net Trade Receivables (INR lakhs)", 20_000, 25_000],
            ["Net Operating Revenue (INR crores)", 1000, 1000]]
    case = confirm(scan_workbooks([fixture_sheet(rows)]))
    latest = next(row for row in case.statements if row.fiscal_year == 2026)
    assert latest.amounts["receivables"] == 250
    trace = latest.provenance["receivables"]
    assert (trace.sheet, trace.cell, trace.raw, trace.unit, trace.raw_value) == ("Standalone", "C2", 25_000, "lakhs", "25000")
    dsri = next(item for item in analyze(case)["periods"][-1]["beneish"]["indices"] if item["id"] == "DSRI")
    assert dsri["value"] == 1.25 and dsri["flagged"] is True


def test_workbook_mapping_preserves_missing_formula_and_raw_invalid_sign():
    rows = [["Particulars", "Mar 2025", "Mar 2026"], ["Trade receivables", "N/A", 0],
            ["Operating cash flow", -9, "=1+1"], ["Inventory", None, -2], ["Total expenses", "#DIV/0!", 30]]
    blob, filename = fixture_sheet(rows)
    blocks = scan_workbooks([(blob, filename)])
    assert any("cached value" in warning for warning in blocks[0].report["warnings"])
    case = confirm(blocks)
    first, second = case.statements
    assert first.amounts["receivables"] is None and first.provenance["receivables"].raw_value == "N/A"
    assert first.amounts["operating_cash_flow"] == -9
    assert first.amounts["inventory"] is None and "inventory" not in first.amount_issues
    assert first.amount_issues["total_expenses"] == "invalid_input"
    assert first.provenance["total_expenses"].raw_value == "#DIV/0!"
    assert second.amounts["receivables"] == 0
    assert second.amounts["operating_cash_flow"] is None and second.amount_issues["operating_cash_flow"] == "missing_formula_cache"
    assert second.amounts["inventory"] is None and second.amount_issues["inventory"] == "invalid_input"
    assert second.provenance["inventory"].raw == -2 and second.provenance["inventory"].cell == "C4"


def test_valid_cached_formula_keeps_amount_and_legacy_manual_route_reports_missing_cache():
    blob, name = fixture_sheet([["Particulars", "Mar 2025", "Mar 2026"], ["Net profit", "=1+1", "=1+2"]])
    output = BytesIO()
    with zipfile.ZipFile(BytesIO(blob)) as source, zipfile.ZipFile(output, "w") as target:
        for part in source.namelist():
            data = source.read(part)
            if part in ("[Content_Types].xml", "_rels/.rels"):
                data = data.replace(b"xl/workbook.xml", b"xl/disclosure/statements.xml")
            if part == "xl/workbook.xml":
                part = "xl/disclosure/statements.xml"
            if part == "xl/_rels/workbook.xml.rels":
                part = "xl/disclosure/_rels/statements.xml.rels"
            if part == "xl/worksheets/sheet1.xml":
                sheet = ElementTree.fromstring(data)
                sheet.find(".//{*}c[@r='C2']/{*}v").text = "3"
                data = ElementTree.tostring(sheet)
            target.writestr(part, data)
    mapping = {"layout": "statements", "company": "Synthetic formula cache", "symbol": "FORMULA", "universe": "Listed",
               "field_rows": {"profit": {"sheet": "Standalone", "row": 2}}, "periods": [
                   {"fiscal_year": year, "basis": "Standalone", "source": "Synthetic workbook", "columns": {"Standalone": col}}
                   for year, col in ((2025, 2), (2026, 3))]}
    older, newer = excel_cases(output.getvalue(), name, json.dumps(mapping))[0].statements
    assert older.amounts["profit"] is None and older.amount_issues["profit"] == "missing_formula_cache"
    assert newer.amounts["profit"] == 3 and newer.provenance["profit"].raw_value == "3"


def test_conflicting_source_scope_and_exact_dates_are_rejected():
    conflicting = fixture_sheet([["Indicator", "Mar 2026 (INR/USD crores)"], ["Net profit", 30]])
    with pytest.raises(ValueError, match="conflicting statement units and currencies"):
        confirm(scan_workbooks([conflicting]))
    mixed_bases = fixture_sheet([["Indicator", "Mar 2026 (Standalone/Consolidated)"], ["Net profit", 30]])
    with pytest.raises(ValueError, match="reporting basis"):
        confirm(scan_workbooks([mixed_bases]))
    first = fixture_sheet([["Indicator", date(2026, 3, 30)], ["Net profit", 30]])
    second = fixture_sheet([["Indicator", date(2026, 3, 31)], ["Total Assets", 100]])
    with pytest.raises(ValueError, match="conflicting exact fiscal closing dates"):
        confirm(scan_workbooks([first, second]))
    rows = b"symbol,company,universe,fiscal_year,basis,source,end_month,revenue\nTEST,Synthetic,Listed,2026-03-31,Standalone,Example,12,100\n"
    with pytest.raises(ValueError, match="Closing month conflicts"):
        csv_cases(rows)


def test_small_reported_nonzero_cannot_replace_explicit_zero_without_review(tmp_path):
    repo = Repository(tmp_path / "isolated.sqlite3")
    case = CompanyCase(company="Synthetic scope", symbol="SMALL", universe="Listed", statements=[
        Statement(fiscal_year=2026, basis="Standalone", source="Synthetic", amounts={"operating_cash_flow": 0})])
    repo.store([case])
    original = case.statements[0]
    amended = case.model_copy(update={"statements": [original.model_copy(update={"amounts": {"operating_cash_flow": 1e-13}})]})
    with pytest.raises(PeriodConflict, match="Confirm a revision"):
        repo.store([amended], merge=True)
    assert repo.get(case_id(case)).statements[0].amounts["operating_cash_flow"] == 0
    repo.store([amended], merge=True, replace=True)
    assert repo.get(case_id(case)).statements[0].amounts["operating_cash_flow"] == 1e-13
    assert repo.revisions(case_id(case))[0][2].amounts["operating_cash_flow"] == 0


def test_replacing_a_disclosed_interval_does_not_blend_financial_payloads(tmp_path):
    repo = Repository(tmp_path / "isolated.sqlite3")
    case = CompanyCase(company="Synthetic date revision", symbol="DATE-REV", universe="Listed", statements=[
        Statement(fiscal_year=2026, basis="Standalone", source="Original interval", fiscal_end=date(2026, 3, 31),
                  fiscal_start=date(2025, 4, 1), amounts={"revenue": 100, "receivables": 25})])
    repo.store([case])
    row = Statement(fiscal_year=2026, basis="Standalone", source="Revised interval", fiscal_end=date(2026, 3, 30),
                    amounts={"revenue": 90})
    update = case.model_copy(update={"statements": [row]})
    with pytest.raises(PeriodConflict):
        repo.store([update], merge=True)
    saved = repo.store([update], merge=True, replace=True)[0].statements[0]
    assert saved.fiscal_start is None and saved.fiscal_end == row.fiscal_end
    assert saved.amounts == {"revenue": 90} and saved.restated
    archived = repo.revisions(case_id(case))[0][2]
    assert archived == case.statements[0]


def test_documented_revision_and_export_preserve_prior_source(tmp_path):
    repo = Repository(tmp_path / "isolated.sqlite3")
    case = demo_cases()[0]
    base = case.statements[0]

    def with_inputs(inputs):
        row = Statement.model_validate({**base.model_dump(), "documented_inputs": inputs})
        return case.model_copy(update={"statements": [row], "sample": None, "samples": []})

    repo.store([with_inputs({"cash_interest_paid_total": documented(100, unit="lakhs")})])
    with pytest.raises(ValueError, match="cannot exceed"):
        repo.store([with_inputs({"cash_interest_paid_in_cfo": documented(2)})], merge=True)
    assert repo.revisions(case_id(case)) == []
    revised = with_inputs({"cash_interest_paid_total": documented(200, unit="lakhs")})
    with pytest.raises(PeriodConflict):
        repo.store([revised], merge=True)
    repo.store([revised], merge=True, replace=True)
    prior = repo.revisions(case_id(case))[0][2]
    assert prior.documented_inputs["cash_interest_paid_total"].crores == 1
    exported, _ = export_case(repo.get(case_id(case)), "csv")
    items = list(csv.DictReader(StringIO(exported.decode("utf-8-sig"))))
    item = next(row for row in items if row["record"] == "Documented input")
    assert (float(item["value"]), item["source_unit"], float(item["raw_amount"]), item["filing"]) == (
        2.0, "lakhs", 200.0, "Synthetic financial note 8, row 4")
    key = case_id(case)
    report = revision_report(key, None, None, repo.revision_page(key))
    audit_rows = list(csv.DictReader(StringIO(export_revisions(report).decode("utf-8-sig"))))
    item = next(row for row in audit_rows if row["field"] == "cash_interest_paid_total_raw")
    assert (item["record"], float(item["previous"]), float(item["current"])) == ("documented_input", 100, 200)


def test_audit_distinguishes_unavailable_input_and_different_intervals():
    current = Statement(fiscal_year=2026, basis="Standalone", source="Synthetic", fiscal_end=date(2026, 3, 31),
                        amounts={"revenue": 100})
    previous = current.model_copy(update={"fiscal_end": date(2026, 3, 30)})
    changed = compare_field("revenue", previous, current)
    assert changed["percentage_reason"] == "different_fiscal_interval" and changed["absolute_change"] is None
    unavailable = current.model_copy(update={"amounts": {"revenue": None}, "amount_issues": {"revenue": "missing_formula_cache"}})
    changed = compare_field("revenue", unavailable, current)
    assert changed["percentage_reason"] == "unavailable_input" and changed["previous_reason_code"] == "missing_formula_cache"


def test_invalid_incremental_documented_inputs_return_validation_error(tmp_path):
    database = tmp_path / "isolated.sqlite3"
    period = {"fiscal_year": 2026, "basis": "Standalone", "source": "Synthetic filing"}
    case = {"company": "Synthetic interest update", "symbol": "INTEREST", "universe": "Listed"}

    def payload(field, value):
        return {**case, "statements": [{**period, "documented_inputs": {field: documented(value)}}]}

    with TestClient(create_app(database, llm_settings=Settings())) as client:
        assert client.post("/api/cases", json=payload("cash_interest_paid_total", 1)).status_code == 201
        rejected = client.post("/api/cases", json=payload("cash_interest_paid_in_cfo", 2))
        assert rejected.status_code == 422
        assert "cannot exceed total cash interest paid" in rejected.json()["detail"]
    repository = Repository(database)
    saved = repository.get("Listed:INTEREST").statements[0]
    assert set(saved.documented_inputs) == {"cash_interest_paid_total"}
    assert repository.revisions("Listed:INTEREST") == []


def test_optional_metadata_does_not_stale_a_saved_brief_and_predecessor_dates_do(tmp_path):
    database = tmp_path / "isolated.sqlite3"
    repo = Repository(database)
    case = demo_cases()[0]
    repo.store([case])
    key = case_id(case)
    path = f"/api/cases/{key}"
    status = Settings(enabled=True, provider="mock")
    selection = {"synthetic": False, "series": case.statements[0].series, "start": 2026, "end": 2026, "consent": False}
    with TestClient(create_app(database, llm_settings=status, brief_provider=MockProvider())) as client:
        original = client.post(path + "/ai-brief", json=selection).json()
        assert original["delivery"] == "generated"
        current = case.statements[0]
        updated = Statement.model_validate({**current.model_dump(), "documented_inputs": {"contract_assets": documented(10)}})
        repo.store([case.model_copy(update={"statements": [updated], "sample": None, "samples": []})], merge=True)
        hit = client.post(path + "/ai-brief", json=selection).json()
        assert hit["delivery"] == "reopened" and hit["report"] == original["report"]
        assert hit["evidence"] == original["evidence"]
        detail = client.get(path, params={"synthetic": False}).json()
        assert detail["case"]["statements"][0]["documented_inputs"]["contract_assets"]["raw"] == 10
        prior = Statement.model_validate({**case.statements[1].model_dump(), "fiscal_end": "2025-03-31"})
        repo.store([case.model_copy(update={"statements": [prior], "sample": None, "samples": []})], merge=True)
        saved = client.get(f"{path}/ai-reports/{original['report']['id']}?synthetic=false").json()
        assert saved["report"]["freshness"] == "stale"
        assert saved["payload"]["evidence"] == original["evidence"]
