import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import brief_service
from backend.brief_budget import plan_brief
from backend.brief_contracts import BriefUsage, EvidenceFact, ProviderQuota
from backend.brief_service import BriefService, SYSTEM_PROMPT
from backend.main import create_app
from backend.providers import BriefError, GroqProvider, Settings
from scripts.probe_groq import run_probes, synthetic_evidence


def test_candidate_identity_is_stable_and_bound_to_scope():
    evidence = synthetic_evidence()
    evidence.facts.append(EvidenceFact(id="SCOPE.1", label="Reporting comparability", value=None, unit=None,
                                     year=None, status="context", note="Synthetic scope limitation"))
    plan = plan_brief(SYSTEM_PROMPT, evidence, Settings())
    assert plan.user == plan_brief(SYSTEM_PROMPT, evidence, Settings()).user
    other = plan_brief(SYSTEM_PROMPT, evidence.model_copy(update={"basis": "Standalone"}), Settings())
    assert {c.id for c in plan.registry.candidates}.isdisjoint(c.id for c in other.registry.candidates)
    assert all(set(c.finding.evidence_ids) <= plan.visible_ids for c in plan.registry.candidates)
    assert any(f.evidence_ids == ["SCOPE.1"] and "comparability" in f.text for f in plan.registry.data_limitations)


@pytest.mark.parametrize("mode", ["strict_schema", "json_object"])
def test_priority_selection_renders_valid_numbers_and_supports_unselected_sections(mode):
    evidence = synthetic_evidence()
    settings = Settings(enabled=True, api_key="synthetic-local-fixture", response_mode=mode)

    def handle(request):
        body = json.loads(request.content)
        candidates = json.loads(body["messages"][1]["content"])["candidates"]
        trend = next(id_ for id_, section, _, _ in candidates if section == "historical_trends")
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
            "message": {"content": json.dumps({"selected_ids": [trend]})}}]})

    async def load():
        return evidence

    result = asyncio.run(BriefService(settings, GroqProvider(settings, transport=httpx.MockTransport(handle))).generate(True, load))
    assert result.response_mode == mode and result.coverage.selected_candidates == 1
    assert "decreased from 100 crore INR" in result.brief.historical_trends[0].text
    assert {"key_concerns", "earnings_quality", "alternative_explanations", "investigation_questions"} <= set(result.coverage.supplemented_sections)
    assert not result.brief.financial_distress
    assert "contrary evidence" in result.brief.alternative_explanations[0].text
    assert any("FY2026.Altman" in finding.evidence_ids for finding in result.brief.data_limitations)


def test_json_object_budget_counts_no_schema_and_keeps_full_evidence():
    strict = plan_brief(SYSTEM_PROMPT, synthetic_evidence(), Settings()).budget
    basic = plan_brief(SYSTEM_PROMPT, synthetic_evidence(), Settings(response_mode="json_object")).budget
    assert strict.sendable and basic.sendable
    assert strict.sent_records == basic.sent_records == 5
    assert strict.candidates == basic.candidates > 0
    assert strict.schema_tokens > basic.schema_tokens == 0
    assert strict.estimated_input_tokens - basic.estimated_input_tokens == strict.schema_tokens
    assert strict.completion_budget == basic.completion_budget == 1500


def test_mode_configuration_never_silently_substitutes_a_mode(monkeypatch):
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_RESPONSE_MODE", "json_object")
    assert Settings.from_env().status().response_mode == "json_object"
    monkeypatch.setenv("GROQ_RESPONSE_MODE", "synthetic incorrect private setting")
    status = Settings.from_env().status()
    assert not status.configured and status.response_mode is None
    assert "private setting" not in status.model_dump_json()


def test_provider_failure_remains_visible_and_local_fallback_does_not_call_provider(tmp_path):
    calls = []
    # Let the synthetic request reach MockTransport even without the optional tokenizer cache.
    settings = Settings(enabled=True, api_key="synthetic-test-key", response_mode="strict_schema",
                        groq_request_tokens=20_000, groq_tokens_per_minute=20_000)

    def respond(request):
        calls.append(json.loads(request.content)["response_format"]["type"])
        return httpx.Response(400, json={"error": {"code": "json_validate_failed", "type": "invalid_request_error",
                                                  "failed_generation": '{"synthetic private fragment": true}'},
                                         "usage": {"prompt_tokens": 1000, "completion_tokens": 24, "total_tokens": 1024}})

    provider = GroqProvider(settings, transport=httpx.MockTransport(respond))
    with TestClient(create_app(tmp_path / "fallback.sqlite3", llm_settings=settings, brief_provider=provider)) as client:
        case = client.get("/api/cases").json()[0]
        case_path = f"/api/cases/{case['id']}"
        selection = dict(synthetic=True, series=client.get(case_path).json()["analysis"]["series"],
                         start=case["year"], end=case["year"], consent=True)
        failed = client.post(case_path + "/ai-brief", json=selection)
        fallback = client.post(case_path + "/ai-brief/fallback", json={**selection, "consent": False})
    assert calls == ["json_schema"]
    assert failed.status_code == 502
    diagnostic = failed.json()["diagnostic"]
    assert diagnostic["response_mode"] == "strict_schema" and diagnostic["upstream_status"] == 400
    assert diagnostic["usage"]["total_tokens"] == 1024
    assert diagnostic["provider_error"]["failed_generation"] == "json_object"
    assert "synthetic private fragment" not in failed.text and "brief" not in failed.json()
    assert fallback.status_code == 200 and fallback.headers["cache-control"] == "no-store"
    report = fallback.json()
    assert report["report_kind"] == "deterministic" and report["coverage"]["selected_candidates"] == 0
    assert "provider" not in report and report["brief"]["executive_summary"]["evidence_ids"]


def test_reported_usage_releases_local_reservation_without_releasing_provider_window(monkeypatch):
    moment = 100.0
    monkeypatch.setattr(brief_service, "monotonic", lambda: moment)
    service = BriefService(Settings(), None)
    service._admit_tokens(6571)
    service._record_provider_result(None, None)
    assert service.reservations[-1] == (100.0, 6571)
    moment = 101.0
    quota = ProviderQuota(limit_tokens=8000, remaining_tokens=2509, reset_tokens_seconds=25)
    service._record_provider_result(quota, BriefUsage(prompt_tokens=5335, completion_tokens=271, total_tokens=5606))
    assert service.reservations[-1] == (100.0, 5606)
    with pytest.raises(BriefError) as caught:
        service._admit_tokens(4762)
    assert caught.value.diagnostic.kind == "local_token_window" and caught.value.retry_after == 59
    assert caught.value.diagnostic.quota.remaining_tokens == 2509
    moment = 160.0
    service._admit_tokens(4762)
    assert list(service.reservations) == [(160.0, 4762)]


async def collect_probes(settings, **options):
    return [row async for row in run_probes(settings, **options)]


def test_probe_dry_run_and_quota_stop_do_not_send_extra_requests():
    settings = Settings(api_key="synthetic-test-key", output_tokens=768, retries=0)
    calls = []

    def handle(request):
        calls.append(1)
        return httpx.Response(200, headers={"x-ratelimit-remaining-tokens": "10"}, json={
            "choices": [{"finish_reason": "stop", "message": {"content": '{"status":"ok"}'}}],
        })

    transport = httpx.MockTransport(handle)
    dry = asyncio.run(collect_probes(settings, transport=transport))
    assert not calls and len(dry) == 4 and all(row["reason"] == "dry_run" for row in dry)
    hosted_mock = asyncio.run(collect_probes(settings, hosted=True, transport=transport))
    assert calls == [1] and hosted_mock[0]["status"] == "passed"
    assert all(row["reason"] == "provider_quota_headroom" for row in hosted_mock[1:])


def test_probe_uses_json_object_only_when_the_compact_strict_probe_fails():
    # Exercise the four-response sequence independently of the conservative no-cache token estimate.
    settings = Settings(api_key="synthetic-test-key", output_tokens=768, retries=0, groq_tokens_per_minute=20_000)
    attempted = []

    def handle(request):
        payload = json.loads(request.content)
        fmt = payload["response_format"]
        name = fmt.get("json_schema", {}).get("name", fmt["type"])
        attempted.append(name)
        if name == "probe_status":
            content = '{"status":"ok"}'
        elif name == "json_object":
            user = json.loads(payload["messages"][1]["content"])
            content = json.dumps({"selected_ids": [user["candidates"][0][0]]})
        else:
            return httpx.Response(400, json={"error": {"code": "json_validate_failed",
                                                      "failed_generation": "synthetic fragment {"}})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]})

    rows = asyncio.run(collect_probes(settings, hosted=True, transport=httpx.MockTransport(handle)))
    assert attempted == ["probe_status", "financial_candidate_selection", "financial_brief", "json_object"]
    assert [row["status"] for row in rows] == ["passed", "rejected", "rejected", "passed"]
    assert rows[1]["provider_code"] == "json_validate_failed" and rows[1]["failed_generation"] == "invalid_json"
    assert rows[-1]["semantic_valid"] and "synthetic fragment" not in json.dumps(rows)
