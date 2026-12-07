"""Synthetic and independent acceptance cases for the WS-RWQ-01 observation."""

from datetime import date
from io import BytesIO, StringIO
import csv
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.analysis import RECEIVABLES_COMPARISON_VERSION, analyze, analyze_period, observation
from backend.brief_budget import plan_brief
from backend.brief_evidence import prepare_evidence
from backend.brief_semantics import ClaimError, render_claim
from backend.brief_service import SYSTEM_PROMPT
from backend.exports import export_case
from backend.main import create_app
from backend.models import MERGED_VINTAGE_WARNING, CompanyCase, SourceCell, Statement
from backend.providers import MockProvider, ProviderResult, Settings
from backend.store import Repository, case_id


def filed_period(year, receivables, revenue):
    return Statement(fiscal_year=year, basis="Consolidated", currency="INR", fiscal_start=date(year - 1, 4, 1),
                     fiscal_end=date(year, 3, 31), source=f"Synthetic FY{year} filing", amounts={
        "receivables": receivables, "revenue": revenue, "operating_cash_flow": 30, "profit": 20}, provenance={
        field: SourceCell(file="synthetic-company.xlsx", sheet=sheet, cell=f"C{year - 2020}", label=label,
                          unit="lakhs", raw=None if value is None else value * 100)
        for field, sheet, label, value in (("receivables", "Balance sheet", "Net trade receivables", receivables),
                                          ("revenue", "Profit and loss", "Net operating revenue", revenue))
    })


def comparison_case(current=(118, 1100), prior=(100, 1000)):
    return CompanyCase(company="Synthetic receivables review", symbol="RWQ-01", universe="Listed", sector="Manufacturing",
                       statements=[filed_period(2026, *current), filed_period(2025, *prior)])


def selected(case):
    return analyze(case, start=2026, end=2026)


def documented(value):
    return {"raw": value, "unit": "crores", "reference": "Synthetic source note"}


def test_comparison_reuses_legacy_difference_and_cites_immediate_predecessor_outside_range():
    case = comparison_case()
    period, = selected(case)["periods"]
    result = period["receivables_comparison"]
    assert (period["year"], period["prior_year"], period["basis"], period["currency"]) == (2026, 2025, "Consolidated", "INR")
    assert result["id"] == "WS-RWQ-01" and result["classification"] == "descriptive"
    assert result["methodology_id"] == RECEIVABLES_COMPARISON_VERSION and result["scope"] == "disclosed_intervals"
    # Independent arithmetic in crore. Net receivables increased by 18/100 and revenue by 100/1000.
    assert result["receivables_growth"] == pytest.approx(18 / 100)
    assert result["revenue_growth"] == pytest.approx(100 / 1000)
    assert result["value"] == pytest.approx((18 / 100) - (100 / 1000))
    assert result["investigation_lead"] is True
    assert {(row["year"], row["field"], row["sources"][0]["cell"]) for row in result["inputs"]} == {
        (2026, "receivables", "C6"), (2026, "revenue", "C6"), (2025, "receivables", "C5"), (2025, "revenue", "C5")}
    legacy = next(item for item in period["signals"] if item["id"] == "REC")
    assert legacy["value"] == result["value"]
    assert legacy["direction"] == "above" and legacy["threshold"] == .15 and legacy["weight"] == 3
    assert legacy["flagged"] is False
    assert not observation("REC", "Legacy", "Legacy", "above", .15, "Legacy", .15, "percentage_points")["flagged"]


@pytest.mark.parametrize("current,prior,expected,reason,lead", [
    ((110, 1100), (100, 1000), 0, None, False),
    ((110, 1200), (100, 1000), -.10, None, False),
    ((90, 800), (100, 1000), .10, None, True),
    ((0, 1100), (100, 1000), -1.10, None, False),
    ((118, 1100), (0, 1000), None, "zero_denominator", False),
    ((0, 1100), (0, 1000), None, "indeterminate", False),
    ((118, 1100), (100, 0), None, "zero_denominator", False),
    ((None, 1100), (100, 1000), None, "missing_inputs", False),
    ((118, 1100), (5e-324, 1000), None, "non_finite", False),
])
def test_values_and_availability(current, prior, expected, reason, lead):
    case = comparison_case(current, prior)
    result = selected(case)["periods"][0]["receivables_comparison"]
    assert result["value"] == (None if expected is None else pytest.approx(expected))
    assert result["reason_code"] == reason
    assert result["investigation_lead"] is lead
    evidence = prepare_evidence(case, selected(case), False)
    fact = next(fact for fact in evidence.facts if fact.id == "FY2026.REC")
    assert (fact.receivables_lead is not None) is lead


@pytest.mark.parametrize("amend", [
    {"fiscal_year": 2024}, {"basis": "Standalone"}, {"currency": "USD"}, {"end_month": 12},
    {"fiscal_start": date(2024, 7, 1)}, {"restated": True}, {"warnings": [MERGED_VINTAGE_WARNING]},
])
def test_intentionally_incompatible_predecessor_blocks_new_comparison(amend):
    case = comparison_case()
    current, prior = case.statements
    period = analyze_period(current, prior.model_copy(update=amend), case)
    assert period["receivables_comparison"]["reason_code"] == "incompatible_periods"
    assert period["receivables_comparison"]["investigation_lead"] is False


def test_matching_closes_and_leap_years_check_available_scope():
    case = comparison_case()
    earlier, later = filed_period(2024, 100, 1000), filed_period(2025, 118, 1100)
    result = analyze_period(later, earlier, case)["receivables_comparison"]
    assert result["scope"] == "disclosed_intervals" and result["investigation_lead"]
    for fields, scope in (({"fiscal_start": None}, "disclosed_closes"),
                          ({"fiscal_start": None, "fiscal_end": None}, "closing_month"),
                          ({"fiscal_start": None, "fiscal_end": None, "end_month": None}, None)):
        row = analyze_period(later.model_copy(update=fields), earlier.model_copy(update=fields), case)
        assert row["receivables_comparison"]["scope"] == scope
        assert row["receivables_comparison"]["investigation_lead"] is (scope is not None)
        assert row["signals"][1]["value"] == pytest.approx(.08)


@pytest.mark.parametrize("label", ["Gross Trade Receivables", "Overdue trade receivables", "Receivables aging", "Unbilled revenue"])
def test_mapped_source_cannot_substitute_for_full_net_trade_receivables(label):
    case = comparison_case()
    current, prior = case.statements
    wrong = current.provenance["receivables"].model_copy(update={"label": label})
    period = analyze_period(current.model_copy(update={"provenance": {**current.provenance, "receivables": wrong}}), prior, case)
    assert period["receivables_comparison"]["reason_code"] == "invalid_input"
    assert period["signals"][1]["value"] == pytest.approx(.08)


def test_evidence_only_fields_cannot_fill_missing_operands_and_financial_issuer_abstains():
    case = comparison_case(current=(None, 1100))
    current, prior = case.statements
    updated = Statement.model_validate({**current.model_dump(), "documented_inputs": {
        "cash_interest_paid_total": documented(5), "cash_interest_paid_in_cfo": documented(0), "cash_taxes_in_cfo": documented(-1),
        "trade_receivables_gross": documented(125), "receivables_over_six_months": documented(50), "contract_assets": documented(20),
    }})
    expected = analyze_period(current, prior, case)
    assert analyze_period(updated, prior, case) == expected
    assert expected["receivables_comparison"]["reason_code"] == "missing_inputs"
    financial = comparison_case().model_copy(update={"company_type": "financial"})
    assert selected(financial)["periods"][0]["receivables_comparison"]["reason_code"] == "not_applicable"
    unknown = comparison_case().model_copy(update={"sector": "Unknown"})
    comparison = selected(unknown)["periods"][0]["receivables_comparison"]
    assert comparison["reason_code"] == "model_not_configured" and not comparison["investigation_lead"]


def test_mismatched_cell_amount_prevents_a_source_backed_lead():
    case = comparison_case()
    current, prior = case.statements
    old_cell = current.provenance["receivables"].model_copy(update={"raw": 11900})
    row = current.model_copy(update={"provenance": {**current.provenance, "receivables": old_cell}})
    comparison = analyze_period(row, prior, case)["receivables_comparison"]
    assert comparison["reason_code"] == "invalid_input" and "does not reconcile" in comparison["reason"]
    assert not comparison["investigation_lead"]


@pytest.mark.parametrize("mode", ["strict_schema", "json_object"])
def test_budgeted_candidate_reuses_receivables_fact_and_validates_direction(mode):
    case = comparison_case()
    analysis = selected(case)
    evidence = prepare_evidence(case, analysis, False)
    prior_shape = dict(analysis, periods=[{key: val for key, val in analysis["periods"][0].items() if key != "receivables_comparison"}])
    old_evidence = prepare_evidence(case, prior_shape, False)
    settings = Settings(response_mode=mode)
    old_plan = plan_brief(SYSTEM_PROMPT, old_evidence, settings)
    plan = plan_brief(SYSTEM_PROMPT, evidence, settings)
    assert plan.budget.request_target == old_plan.budget.request_target == 7000
    assert plan.budget.sendable == old_plan.budget.sendable
    assert plan.budget.sendable == (plan.budget.tokenizer == "o200k_harmony")
    assert 0 <= plan.budget.estimated_total_tokens - old_plan.budget.estimated_total_tokens <= 8
    assert plan.budget.evidence_records == old_plan.budget.evidence_records
    assert plan.budget.candidates == old_plan.budget.candidates
    fact = next(fact for fact in evidence.facts if fact.id == "FY2026.REC")
    assert {(source.year, source.sheet, source.cell) for source in fact.sources} == {
        (2026, "Balance sheet", "C6"), (2025, "Balance sheet", "C5"),
        (2026, "Profit and loss", "C6"), (2025, "Profit and loss", "C5")}
    lead, = [candidate for candidate in plan.registry.candidates if candidate.intent == "receivables_growth_gap"]
    assert lead.section == "investigation_questions" and lead.finding.evidence_ids == [fact.id]
    assert "8 pp above" in lead.finding.text and "FY2025" in lead.finding.text and "subsequent collections" in lead.finding.text
    assert all(candidate.finding.evidence_ids != [fact.id] for candidate in plan.registry.candidates if candidate.section == "key_concerns")
    assert any(candidate.intent == "billing_hypothesis" and candidate.finding.evidence_ids == [fact.id]
               for candidate in plan.registry.candidates)
    assert "synthetic-company.xlsx" not in plan.user
    wire = json.loads(plan.user)
    assert "receivables_lead" not in plan.user and len(wire["candidates"]) == len(plan.registry.candidates)
    for wrong in (fact.model_copy(update={"value": .25}), fact.model_copy(update={"receivables_lead": None}),
                  fact.model_copy(update={"receivables_lead": fact.receivables_lead.model_copy(update={"prior_year": 2024})})):
        with pytest.raises(ClaimError, match="one comparable positive"):
            render_claim("receivables_growth_gap", [wrong], evidence, "investigation_questions")


def test_csv_and_xlsx_include_descriptive_result_and_prior_source_outside_export_range():
    case = comparison_case()
    csv_bytes, _ = export_case(case, "csv", start=2026, end=2026, synthetic=True)
    xlsx_bytes, _ = export_case(case, "xlsx", start=2026, end=2026, synthetic=True)
    with BytesIO(xlsx_bytes) as stream:
        book = load_workbook(stream, read_only=True, data_only=True)
        header, *data = book.active.values
        rows = [dict(zip(header, row)) for row in data]
        book.close()
    for data in ([*csv.DictReader(StringIO(csv_bytes.decode("utf-8-sig")))], rows):
        observation_row, = [row for row in data if row["record"] == "Descriptive observation"]
        assert float(observation_row["value"]) == pytest.approx(.08)
        assert observation_row["id"] == RECEIVABLES_COMPARISON_VERSION
        assert observation_row["status"] == "Descriptive investigation lead" and not observation_row["threshold"]
        operands = [row for row in data if row["record"] == "Observation operand"]
        assert {(str(row["year"]), row["sheet"], row["cell"]) for row in operands} == {
            ("2026", "Balance sheet", "C6"), ("2025", "Balance sheet", "C5"),
            ("2026", "Profit and loss", "C6"), ("2025", "Profit and loss", "C5")}


def test_report_reuse_and_staleness_with_new_lead_and_evidence_only_inputs(tmp_path):
    database = tmp_path / "synthetic.sqlite3"
    case = comparison_case()
    repo = Repository(database)
    repo.store([case])
    prefix = f"/api/cases/{case_id(case)}"
    scope = {"synthetic": False, "series": "Consolidated:INR", "start": 2026, "end": 2026, "consent": False}

    class RecordingProvider(MockProvider):
        calls = 0
        reject = False

        async def generate(self, system, user):
            self.calls += 1
            if self.reject:
                return ProviderResult('{"selected_ids":["synthetic-unapproved"]}', finish_reason="stop")
            return await super().generate(system, user)

    provider = RecordingProvider()
    with TestClient(create_app(database, llm_settings=Settings(enabled=True, provider="mock"), brief_provider=provider)) as client:
        generated = client.post(prefix + "/ai-brief", json=scope)
        assert generated.status_code == 200
        original = generated.json()
        assert original["delivery"] == "generated" and provider.calls == 1
        report = original["report"]
        assert any("8 pp above" in item["text"] for item in original["brief"]["investigation_questions"])

        current, prior = case.statements
        updated = Statement.model_validate({**current.model_dump(), "documented_inputs": {"contract_assets": documented(5)}})
        repo.store([case.model_copy(update={"statements": [updated]})], merge=True)
        reopened = client.post(prefix + "/ai-brief", json=scope).json()
        assert reopened["delivery"] == "reopened" and provider.calls == 1
        assert reopened["report"] == report and reopened["evidence"] == original["evidence"]

        amended = prior.model_copy(update={"amounts": {"receivables": 103}, "provenance": {}})
        repo.store([case.model_copy(update={"statements": [amended]})], merge=True, replace=True)
        url = f"{prefix}/ai-reports/{report['id']}?synthetic=false"
        history = client.get(url).json()
        assert history["report"]["freshness"] == "stale" and history["payload"]["evidence"] == original["evidence"]
        selection = {key: val for key, val in scope.items() if key != "consent"}
        revised = client.get(prefix, params=selection).json()
        assert revised["analysis"]["periods"][0]["receivables_comparison"]["reason_code"] == "incompatible_periods"
        assert client.post(prefix + "/ai-brief/reuse", json=selection).json()["report"] is None
        provider.reject = True
        assert client.post(prefix + "/ai-brief/regenerate", json=scope).status_code == 502
        assert client.get(url).json() == history and provider.calls == 2
        fallback = client.post(prefix + "/ai-brief/fallback", json=scope).json()
        assert fallback["report"]["report_mode"] == "deterministic" and provider.calls == 2
