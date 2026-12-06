import asyncio
from dataclasses import replace
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import brief_budget, brief_service
from backend.brief_candidates import build_registry
from backend.brief_contracts import BriefEvidence, BriefSource, EvidenceFact, FinancialBrief
from backend.brief_evidence import input_facts, provider_input
from backend.brief_service import BriefService, SYSTEM_PROMPT, validate_brief
from backend.main import create_app
from backend.providers import BriefError, GroqProvider, Settings


def large_ledger():
    facts = []
    for year in range(2022, 2027):
        for key, status in (
            ("BENEISH", "flagged"), ("BENEISH.DSRI", "observation"), ("BENEISH.GMI", "observation"),
            ("BENEISH.AQI", "observation"), ("BENEISH.SGI", "observation"), ("BENEISH.DEPI", "observation"),
            ("BENEISH.SGAI", "observation"), ("BENEISH.LVGI", "observation"), ("BENEISH.TATA", "observation"),
            ("ALTMAN", "unavailable"), ("KS.ANNUAL", "unavailable"), ("CASH", "observation"),
            ("REC", "warning"), ("INV", "flagged"), ("ACC", "observation"), ("LEV", "observation"),
            ("WC", "observation"), ("CONTEXT.zero_long_term_borrowings", "favourable"),
            ("CFO_DEBT", "observation"), ("CFO_LTB", "unavailable"), ("SALES_GROWTH", "observation"),
        ):
            facts.append(EvidenceFact(id=f"FY{year}.{key}", year=year, label=key, unit="multiple", status=status,
                                      value=None if status == "unavailable" else 1.003,
                                      reason_code="missing_inputs" if status == "unavailable" else None,
                                      note="Reviewed synthetic context" if status == "unavailable" else None,
                                      sources=[BriefSource(year=year, file="private.xlsx", sheet="Original",
                                                           cell=f"B{len(facts) + 1}", label=key, unit="crores")]))
    return BriefEvidence(company="Synthetic large issuer", sector="Services", synthetic=True, basis="Consolidated",
                         currency="INR", years=list(range(2022, 2027)), facts=facts)


def test_budget_combined_cap_and_configured_completion_are_distinct(monkeypatch):
    monkeypatch.setattr(brief_budget, "offline_encoder", lambda: None)
    settings = Settings(output_tokens=5000)
    evidence = large_ledger()
    user = provider_input(evidence)
    budget = brief_budget.estimate(SYSTEM_PROMPT, user, settings, len(evidence.facts), len(evidence.facts), False)
    assert budget.tokenizer == "utf8_upper_bound"
    assert budget.user_tokens == len(user.encode())
    assert budget.estimated_input_tokens == budget.system_tokens + budget.user_tokens + budget.schema_tokens + budget.framing_allowance
    assert budget.configured_completion_tokens == 5000 and budget.completion_budget == 2333
    assert budget.estimated_total_tokens == budget.estimated_input_tokens + 2333
    assert budget.request_target == 7000


def test_additional_compaction_preserves_core_material_inputs_and_ids(monkeypatch):
    monkeypatch.setattr(brief_budget, "offline_encoder", lambda: None)
    evidence = large_ledger()
    nominal = Settings(provider="mock", input_tokens=60000)
    estimate = brief_budget.estimate
    user, _ = build_registry(evidence, provider_input(evidence, level=2))
    smallest = estimate(SYSTEM_PROMPT, user, nominal, 0, len(evidence.facts), True)
    plan = brief_budget.plan_brief(SYSTEM_PROMPT, evidence, replace(nominal, input_tokens=smallest.estimated_input_tokens))
    assert plan.budget.sendable and plan.budget.compacted
    assert len(evidence.facts) == 105
    assert plan.budget.sent_records < plan.budget.evidence_records
    assert "cells" not in json.loads(plan.user) and "private.xlsx" not in plan.user
    assert "FY2022.CFO_DEBT" not in plan.visible_ids and "FY2026.CFO_DEBT" in plan.visible_ids
    shipped = {entry["id"]: entry for entry in input_facts(plan.user)}
    for fact in evidence.facts:
        if fact.status != "observation" or "BENEISH" in fact.id:
            assert shipped[fact.id]["value"] == fact.value
            assert shipped[fact.id]["status"] == fact.status
            assert shipped[fact.id].get("reason_code") == fact.reason_code
    assert all(set(candidate.finding.evidence_ids) <= plan.visible_ids for candidate in plan.registry.candidates)
    invalid = {name: [] for name in FinancialBrief.model_fields}
    invalid["executive_summary"] = {"text": "review", "evidence_ids": ["FY2022.CFO_DEBT"]}
    with pytest.raises(BriefError) as failure:
        validate_brief(json.dumps(invalid), evidence, plan.visible_ids)
    assert failure.value.diagnostic.kind == "invalid_citation"


def test_preview_and_oversized_brief_do_not_contact_provider(tmp_path):
    settings = Settings(enabled=True, api_key="synthetic-test-value", input_tokens=1000)
    provider = AsyncMock()
    with TestClient(create_app(tmp_path / "budget.sqlite3", llm_settings=settings, brief_provider=provider)) as client:
        case = client.get("/api/cases").json()[0]
        path = "/api/cases/" + case["id"]
        series = client.get(path).json()["analysis"]["series"]
        args = dict(synthetic=True, series=series, start=case["year"] - 2, end=case["year"], consent=False)
        preview = client.post(path + "/ai-brief/budget", json=args)
        assert preview.status_code == 200 and not preview.json()["sendable"]
        assert preview.headers["cache-control"] == "no-store"
        error = client.post(path + "/ai-brief", json={**args, "consent": True})
        assert error.status_code == 422 and error.json()["code"] == "evidence_too_large"
        assert error.json()["diagnostic"]["budget"] == preview.json()
    provider.generate.assert_not_awaited()


@pytest.mark.parametrize(("message", "expected"), [
    ("Limit reached (TPM)", "upstream_token_window"),
    ("Limit reached (RPM)", "upstream_request_window"),
    ("Limit reached (TPD)", "upstream_daily_token_limit"),
    ("Limit reached (RPD)", "upstream_daily_request_limit"),
    ("Unclassified limit", "upstream_quota_unknown"),
])
def test_upstream_429_headers_are_parsed_and_never_retried(message, expected):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(429, headers={
            "Retry-After": "1", "X-RateLimit-Limit-Tokens": "8000", "X-RateLimit-Remaining-Tokens": "10",
            "X-RateLimit-Reset-Tokens": "5.5s", "X-RateLimit-Remaining-Requests": "512",
            "X-RateLimit-Reset-Requests": "1m2.5s",
        }, json={"error": {"message": message + " UPSTREAM_PRIVATE_TEXT"}})

    adapter = GroqProvider(Settings(), transport=httpx.MockTransport(handle))
    with pytest.raises(BriefError) as caught:
        asyncio.run(adapter.generate("system", "{}"))
    error = caught.value
    assert error.diagnostic.kind == expected and error.diagnostic.upstream_status == 429
    assert error.diagnostic.quota.remaining_requests == 512
    assert error.diagnostic.quota.reset_requests_seconds == 62.5
    assert error.diagnostic.quota.limit_tokens == 8000
    assert error.diagnostic.quota.remaining_tokens == 10
    assert error.retry_after == {"upstream_token_window": 6, "upstream_daily_request_limit": 63}.get(expected, 1)
    assert "UPSTREAM_PRIVATE_TEXT" not in str(error)
    assert len(calls) == 1


def test_local_window_reserves_combined_tokens_until_expired(monkeypatch):
    moment = 45.0
    monkeypatch.setattr(brief_service, "monotonic", lambda: moment)
    service = BriefService(Settings(), None)
    service._admit_tokens(4900)
    with pytest.raises(BriefError) as caught:
        service._admit_tokens(4900)
    assert caught.value.code == "local_cooldown" and caught.value.retry_after == 60
    assert caught.value.diagnostic.kind == "local_token_window"
    assert caught.value.diagnostic.upstream_status is None
    moment = 105.0
    service._admit_tokens(4900)
    assert service.status().cooldown_seconds == 0


@pytest.mark.parametrize(("status", "code", "kind"), [
    (200, "invalid_brief", "output_truncated"),
    (401, "provider_auth", "provider_auth"),
    (413, "provider_request_too_large", "provider_request_too_large"),
])
def test_provider_failure_has_distinct_diagnostics_and_no_retries(status, code, kind):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, json={"choices": [{"finish_reason": "length", "message": {"content": "partial"}}],
                                            "usage": {"prompt_tokens": 3000, "completion_tokens": 1500,
                                                      "completion_tokens_details": {"reasoning_tokens": 1300}}})

    provider = GroqProvider(Settings(), transport=httpx.MockTransport(handle))
    with pytest.raises(BriefError) as caught:
        asyncio.run(provider.generate("system", "{}"))
    assert caught.value.code == code and caught.value.diagnostic.kind == kind
    if status == 200:
        assert caught.value.diagnostic.finish_reason == "length"
        assert caught.value.diagnostic.usage.reasoning_tokens == 1300
    assert len(calls) == 1
