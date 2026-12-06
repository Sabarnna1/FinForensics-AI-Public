import asyncio
import json

import httpx
import pytest

from backend.brief_budget import plan_brief
from backend.brief_contracts import BriefEvidence, EvidenceFact
from backend.brief_evidence import input_facts
from backend.brief_semantics import evidence_trends
from backend.brief_service import BriefService, SYSTEM_PROMPT, validate_brief
from backend.providers import BriefError, GroqProvider, Settings


def fact(key, year, value, *, status="observation", operator=None, threshold=None, unit="multiple"):
    return EvidenceFact(id=f"FY{year}.{key}", label=key, year=year, value=value, status=status, unit=unit,
                        review_operator=operator, review_threshold=threshold)


@pytest.fixture
def evidence():
    facts = [fact("CFO", 2025, 4513, unit="crores"), fact("CFO", 2026, 2357, unit="crores"),
             fact("WC", 2025, -6639, unit="crores"), fact("WC", 2026, 2061, unit="crores"),
             fact("PAT", 2025, 1000, unit="crores"), fact("PAT", 2026, 1000, unit="crores"),
             fact("CASH", 2025, .55, status="flagged", operator="<", threshold=.7),
             fact("CASH", 2026, .3, status="flagged", operator="<", threshold=.7),
             fact("BENEISH.SGI", 2026, 1.1, status="flagged", operator=">", threshold=1),
             fact("BENEISH.DSRI", 2025, .97, operator=">", threshold=1),
             fact("BENEISH.DSRI", 2026, 1.12, status="flagged", operator=">", threshold=1),
             fact("BENEISH.TATA", 2026, .01234, status="flagged", operator=">", threshold=0, unit="percent"),
             fact("BENEISH.GMI", 2026, 1.05, status="flagged", operator=">", threshold=1),
             fact("CFO_LTB", 2026, None, status="unavailable")]
    # Synthetic demonstration of the financial shape and claim rules, not an issuer dataset.
    return BriefEvidence(company="Synthetic issuer", sector="Industrials", synthetic=True, basis="Consolidated",
                         currency="INR", years=[2025, 2026], facts=facts,
                         trends=evidence_trends(facts, [{"year": 2026, "prior_year": 2025}]))


def brief(intent, ids):
    return {"executive_summary": {"text": intent, "evidence_ids": ids}, "key_concerns": [],
            "favourable_observations": [], "historical_trends": [], "earnings_quality": [],
            "financial_distress": [], "alternative_explanations": [], "data_limitations": [],
            "investigation_questions": []}


@pytest.mark.parametrize(("bad", "good", "ids", "rule", "expected"), [
    ("up", "down", ["FY2025.CFO", "FY2026.CFO"], "trend_mismatch", "decreased from 4,513"),
    ("down", "up", ["FY2025.WC", "FY2026.WC"], "trend_mismatch", "increased from -6,639"),
    ("Sales growth indicates aggressive revenue practices", "sales_context", ["FY2026.BENEISH.SGI"],
     "unsupported_intent", "Revenue growth alone does not indicate aggressive accounting"),
    ("above", "below", ["FY2025.BENEISH.DSRI"], "threshold_mismatch", "0.97×, below the 1× cutoff"),
    ("Elevated DSRI implies sales overstatement", "receivables_context", ["FY2026.BENEISH.DSRI"],
     "unsupported_intent", "cannot establish sales overstatement"),
    ("TATA was greater than its rounded value of 1.23%", "above", ["FY2026.BENEISH.TATA"],
     "unsupported_intent", "1.234%, above the 0% cutoff"),
    ("above", "below", ["FY2026.CASH"], "threshold_mismatch", "0.3×, below the 0.7× cutoff"),
    ("GMI proves earnings manipulation", "review", ["FY2026.BENEISH.GMI"],
     "unsupported_intent", "Review the underlying disclosures"),
])
def test_observed_errors_rejected_or_rendered_from_the_ledger(evidence, bad, good, ids, rule, expected):
    with pytest.raises(BriefError) as caught:
        validate_brief(json.dumps(brief(bad, ids)), evidence)
    diagnostic = caught.value.diagnostic.semantic
    assert (diagnostic.rule, diagnostic.section, diagnostic.finding_number) == (rule, "executive_summary", 1)
    assert diagnostic.evidence_ids == ids
    assert expected in validate_brief(json.dumps(brief(good, ids)), evidence).executive_summary.text


def test_trend_facts_cover_zero_crossing_flat_and_undefined(evidence):
    trends = {trend.current_id: trend for trend in evidence.trends}
    assert (trends["FY2026.WC"].direction, trends["FY2026.WC"].signs, trends["FY2026.WC"].change) == ("up", "-+", 8700)
    assert trends["FY2026.WC"].change_pct is None
    assert trends["FY2026.CFO"].change_pct == pytest.approx(-47.77, abs=.01)
    assert trends["FY2026.PAT"].direction == "flat" and trends["FY2026.PAT"].change_pct == 0
    rows = [fact("WC", 2025, 0), fact("WC", 2026, -3), fact("CFO", 2025, None), fact("CFO", 2026, 1)]
    comparable = evidence_trends(rows, [{"year": 2026, "prior_year": 2025}])
    assert comparable[0].direction == "unavailable" and comparable[0].change is None
    assert comparable[1].signs == "0-" and comparable[1].change_pct is None
    assert evidence_trends(rows, [{"year": 2026, "prior_year": None}]) == []


def test_wrong_metric_unavailable_trend_and_mixed_periods_rejected(evidence):
    for intent, ids, rule in [
        ("sales_context", ["FY2026.CASH"], "incompatible_evidence"),
        ("up", ["FY2025.CFO", "FY2026.WC"], "unavailable_trend"),
        ("below", ["FY2026.CFO_LTB"], "incompatible_evidence"),
    ]:
        with pytest.raises(BriefError) as caught:
            validate_brief(json.dumps(brief(intent, ids)), evidence)
        assert caught.value.diagnostic.semantic.rule == rule


def test_alternative_explanations_are_compatible_hypotheses(evidence):
    output = brief("review", ["FY2026.CFO"])
    output["alternative_explanations"] = [{"text": "timing_hypothesis", "evidence_ids": ["FY2026.CFO"]}]
    assert validate_brief(json.dumps(output), evidence).alternative_explanations[0].text.startswith("Hypothesis to test:")
    output["alternative_explanations"][0]["text"] = "review"
    with pytest.raises(BriefError):
        validate_brief(json.dumps(output), evidence)


def test_close_threshold_keeps_visible_precision_and_engine_flag(evidence):
    near = fact("BENEISH.TATA", 2025, .00000000001, operator=">", threshold=0, unit="percent")
    evidence = evidence.model_copy(update={"facts": [*evidence.facts, near]})
    result = validate_brief(json.dumps(brief("above", [near.id])), evidence).executive_summary.text
    assert "0.000000001%, above the 0% cutoff" in result
    assert "did not flag" in result
    with pytest.raises(BriefError):
        validate_brief(json.dumps(brief("equal", [near.id])), evidence)


def test_mock_transport_cannot_assign_its_own_trend_or_citations(evidence):
    calls = []
    settings = Settings(enabled=True, api_key="offline-placeholder")

    def handle(request):
        calls.append(1)
        wire = json.loads(request.content)
        body = wire["messages"][1]["content"]
        assert wire["response_format"]["json_schema"]["schema"]["required"] == ["selected_ids"]
        facts = input_facts(body)
        candidates = json.loads(body)["candidates"]
        pair = ["FY2025.CFO", "FY2026.CFO"]
        directions = [intent for _, section, intent, rows in candidates
                      if section == "historical_trends" and [facts[index]["id"] for index in rows] == pair]
        assert directions == ["down"]
        output = {"selected_ids": [{"intent": "up", "evidence_ids": pair}]}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output)}}]})

    async def load():
        return evidence

    assert plan_brief(SYSTEM_PROMPT, evidence, settings).budget.sendable
    service = BriefService(settings, GroqProvider(settings, transport=httpx.MockTransport(handle)))
    with pytest.raises(BriefError) as caught:
        asyncio.run(service.generate(True, load))
    assert caught.value.diagnostic.rule == "wrong_type"
    assert caught.value.diagnostic.field_path == "$.selected_ids[0]"
    assert calls == [1]
