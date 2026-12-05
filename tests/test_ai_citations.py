import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.brief_budget import compact_json, offline_encoder, plan_brief
from backend.brief_contracts import BriefEvidence, EvidenceFact
from backend.brief_evidence import input_facts
from backend.brief_service import BriefService, SYSTEM_PROMPT, validate_brief
from backend.main import create_app
from backend.providers import BriefError, GroqProvider, MockProvider, ProviderResult, Settings


@pytest.fixture
def evidence():
    rows = [
        ("FY2025.CFO", 2025, -20, "observation"),
        ("FY2025.PAT", 2025, 50, "observation"),
        ("FY2026.CFO", 2026, 75, "observation"),
        ("FY2026.BENEISH.DSRI", 2026, 1.6, "flagged"),
        ("FY2026.CFO_LTB", 2026, None, "unavailable"),
        ("FY2026.CONTEXT.zero_long_term_borrowings", 2026, None, "favourable"),
        ("KS.POOLED", None, None, "unavailable"),
    ]
    return BriefEvidence(company="Synthetic issuer", sector="Industrials", synthetic=True,
                         basis="Consolidated", currency="INR", years=[2025, 2026], facts=[
                             EvidenceFact(id=id_, year=year, value=value, status=status, label=id_, unit=None)
                             for id_, year, value, status in rows])


def valid_payload(evidence):
    plan = plan_brief(SYSTEM_PROMPT, evidence, Settings())
    mock = asyncio.run(MockProvider().generate(SYSTEM_PROMPT, plan.user))
    return json.loads(mock.text)


def test_provider_schema_and_budget_use_exact_transmitted_ids(evidence):
    calls = []
    settings = Settings(enabled=True, api_key="offline-placeholder")

    def handle(request):
        calls.append(1)
        body = json.loads(request.content)
        schema = body["response_format"]["json_schema"]["schema"]
        ids = schema["$defs"]["CitedFinding"]["properties"]["evidence_ids"]["items"]["enum"]
        assert ids == [item["id"] for item in input_facts(body["messages"][1]["content"])]
        assert ids == [fact.id for fact in evidence.facts]
        assert "CFO" not in ids and "KS.POOLED" in ids
        plan = plan_brief(SYSTEM_PROMPT, evidence, settings)
        wire = compact_json(schema)
        encoder = offline_encoder()
        assert plan.budget.schema_tokens == (len(encoder.encode_ordinary(wire)) if encoder else len(wire.encode()))
        output = {
            "executive_summary": {"text": "Cash recovery warrants follow-up.", "evidence_ids": ["FY2025.CFO", "FY2026.CFO"]},
            "key_concerns": [{"text": "The prior operating cash outflow contrasts with reported profits.",
                              "evidence_ids": ["FY2025.CFO", "FY2025.PAT"]}],
            "favourable_observations": [{"text": "Zero long-term borrowings explain the undefined coverage ratio.",
                                        "evidence_ids": ["FY2026.CONTEXT.zero_long_term_borrowings", "FY2026.CFO_LTB"]}],
            "historical_trends": [], "earnings_quality": [], "financial_distress": [], "alternative_explanations": [],
            "data_limitations": [{"text": "Confirm transaction sample suitability.", "evidence_ids": ["KS.POOLED"]}],
            "investigation_questions": [],
        }
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output)}}]})

    async def load():
        return evidence

    service = BriefService(settings, GroqProvider(settings, transport=httpx.MockTransport(handle)))
    brief = asyncio.run(service.generate(True, load)).brief
    assert brief.key_concerns[0].evidence_ids == ["FY2025.CFO", "FY2025.PAT"]
    assert brief.data_limitations[0].evidence_ids == ["KS.POOLED"]
    assert calls == [1]


@pytest.mark.parametrize(("id_", "reported"), [
    ("FY2030.CFO", "FY2030.CFO"), ("CFO", "CFO"),
    ("untrusted response with credential-like payload", "[unrecognized identifier redacted]"),
])
def test_wrong_period_shorthand_and_untrusted_ids_are_rejected(evidence, id_, reported):
    output = valid_payload(evidence)
    output["executive_summary"]["evidence_ids"] = [id_]
    with pytest.raises(BriefError) as caught:
        validate_brief(json.dumps(output), evidence)
    detail = caught.value.diagnostic.citation
    assert (detail.section, detail.finding_number, detail.rule) == ("executive_summary", 1, "unknown_id")
    assert detail.invalid_ids == [reported] and "FY2025.CFO" in detail.expected_ids
    if id_ != reported:
        assert id_ not in detail.model_dump_json()


@pytest.mark.parametrize(("ids", "rule"), [
    (["FY2026.CFO_LTB", "FY2025.PAT"], "missing_concern_anchor"),
    (["FY2026.BENEISH.DSRI", "FY2026.BENEISH.DSRI"], "duplicate_id"),
    (["FY2026.CFO"], "id_not_transmitted"),
])
def test_local_diagnostics_preserve_grounding(evidence, ids, rule):
    output = valid_payload(evidence)
    output["key_concerns"][0]["evidence_ids"] = ids
    visible = {fact.id for fact in evidence.facts} - {"FY2026.CFO"}
    with pytest.raises(BriefError) as caught:
        validate_brief(json.dumps(output), evidence, visible)
    detail = caught.value.diagnostic.citation
    assert (detail.section, detail.rule) == ("key_concerns", rule)
    assert "FY2026.CFO" not in detail.expected_ids
    if rule == "missing_concern_anchor":
        assert detail.cited_categories == {"FY2026.CFO_LTB": "unavailable", "FY2025.PAT": "observation"}
        assert detail.expected_ids == ["FY2025.CFO", "FY2026.BENEISH.DSRI"]


def test_failed_citation_preserves_usage_and_never_automatically_resubmits(evidence):
    output = valid_payload(evidence)
    output["favourable_observations"][0]["evidence_ids"] = ["FY2026.CFO_LTB"]
    calls = []

    def handle(request):
        calls.append(1)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output)}}],
                                         "usage": {"prompt_tokens": 2802, "completion_tokens": 942, "total_tokens": 3744}})

    async def load():
        return evidence

    settings = Settings(enabled=True, api_key="offline-placeholder")
    service = BriefService(settings, GroqProvider(settings, transport=httpx.MockTransport(handle)))
    with pytest.raises(BriefError) as caught:
        asyncio.run(service.generate(True, load))
    diagnostic = caught.value.diagnostic
    assert diagnostic.finish_reason == "stop" and diagnostic.usage.total_tokens == 3744
    assert diagnostic.citation.rule == "missing_favourable_anchor"
    assert calls == [1]


def test_local_http_error_exposes_only_safe_citation_data(tmp_path):
    untrusted = "private source and credential-like identifier"

    class InvalidProvider:
        async def generate(self, system, user):
            mock = await MockProvider().generate(system, user)
            output = json.loads(mock.text)
            output["executive_summary"]["evidence_ids"] = [untrusted]
            return ProviderResult(json.dumps(output))

    app = create_app(tmp_path / "citations.sqlite3", llm_settings=Settings(enabled=True, provider="mock"),
                     brief_provider=InvalidProvider())
    with TestClient(app) as client:
        case = client.get("/api/cases").json()[0]
        path = f"/api/cases/{case['id']}"
        series = client.get(path).json()["analysis"]["series"]
        response = client.post(path + "/ai-brief", json=dict(
            synthetic=True, series=series, start=case["year"], end=case["year"], consent=False))

    assert response.status_code == 502 and response.headers["cache-control"] == "no-store"
    assert untrusted not in response.text
    diagnostic = response.json()["diagnostic"]["citation"]
    assert diagnostic["rule"] == "unknown_id" and diagnostic["expected_ids"]
