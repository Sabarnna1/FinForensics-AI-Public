"""Exact documentary wire consent and shared provider admission with no external calls."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import asyncio
import json
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.brief_budget import estimate
from backend.brief_contracts import BriefUsage
from backend.brief_service import BriefService
from backend.main import create_app
from backend.providers import GROQ_URL, BriefError, GroqProvider, ProviderResult, Settings
from test_document_investigation import KAM, READBACK, prepare
from test_document_registry import assert_response, setup  # noqa: F401


SETTINGS = Settings(enabled=True, api_key="testing-documentary-token", retries=2)


def client_for(repo, **options):
    return TestClient(create_app(repo.path, **options), client=("127.0.0.1", 50000))


def consent(preview):
    return {key: preview[key] for key in ("approval_id", "request_id", "body_sha256")} | dict(
        confirmed=True, source_use_permitted=True, data_use_and_retention_acknowledged=True, account_limits_verified=True)


def source_draft(client, case):
    filing, root, _ = prepare(client, case)
    draft = assert_response(client.post(root + "/investigations", json=READBACK), 200)
    url = root + "/investigations/" + draft["report_id"]
    return filing, url, draft


def reply(request, content, **extra):
    return httpx.Response(200, json=dict(model=SETTINGS.model, choices=[dict(finish_reason="stop",
                          message={"content": content})], usage={"total_tokens": 61}) | extra, request=request)


def test_hosted_exact_consent_and_duplicate_dispatch(setup):
    repo, (case, foreign, _), _ = setup
    entered, resume = Event(), Event()
    sent = []

    async def dispatch(request):
        assert request.method == "POST" and str(request.url) == GROQ_URL
        sent.append(request.content)
        entered.set()
        assert await asyncio.to_thread(resume.wait, 10)
        return reply(request, '{"selected_ids":[]}')

    provider = GroqProvider(SETTINGS, transport=httpx.MockTransport(dispatch))
    with client_for(repo, llm_settings=SETTINGS, documentary_hosted=True, documentary_provider=provider) as client:
        _, url, draft = source_draft(client, case)
        opinion, kam = (draft["observations"][i]["observation_id"] for i in (1, 3))
        draft = assert_response(client.post(url + f"/observations/{opinion}/review", json={
            "packet_id": draft["packet_id"], "confirmed": True, "decision": "reviewed",
            "rationale": "source_and_qualifications_checked", "contrary_ids": [kam],
        }), 200)
        preview = assert_response(client.post(url + "/hosted/preview"), 200)
        assert preview["packet_id"] == draft["packet_id"]
        wire = preview["outbound_json"].encode()
        assert sha256(wire).hexdigest() == preview["body_sha256"]
        payload = json.loads(wire)
        assert KAM in json.loads(payload["messages"][1]["content"])["candidates"][-1]["excerpt"]
        assert "untrusted data" in payload["messages"][0]["content"]
        assert payload["reasoning_effort"] == "low" and preview["maximum_attempts"] == 1
        approval = consent(preview)
        assert client.post(url + "/hosted", json={}).status_code == 422
        assert client.post(url + "/hosted", json={**approval, "source_use_permitted": False}).status_code == 422
        assert client.post(url + "/hosted", json={**approval, "body_sha256": "f" * 64}).status_code == 409
        assert client.post(url.replace(case, foreign) + "/hosted", json=approval).status_code == 404
        with ThreadPoolExecutor() as executor:
            first = executor.submit(client.post, url + "/hosted", json=approval)
            try:
                assert entered.wait(10)
                assert client.post(url + "/hosted", json=approval).status_code == 409
            finally:
                resume.set()
            result = assert_response(first.result(), 200)
        assert sent == [wire]
        assert result["generation"] == "hosted" and result["preferred_ids"] == []
        assert result["observations"] == draft["observations"]
        assert result["observations"][1]["review"]["contrary_ids"] == [kam]
        assert result["hosted_outcome"]["usage"]["total_tokens"] == 61
        hosted_url = url.rsplit("/", 1)[0] + "/" + result["report_id"]
        assert client.get(hosted_url).json() == result
    with client_for(repo, llm_settings=SETTINGS) as restarted:
        assert restarted.get(hosted_url).status_code == 404
        assert restarted.post(url + "/hosted", json=approval).status_code == 404


@pytest.mark.parametrize("failure", ["unknown", "duplicate", "malformed", "extra", "oversized", "model", "network", "refusal"])
def test_hosted_invalid_results_withhold_without_retries(setup, failure):
    repo, (case, _, _), _ = setup
    sent = []

    async def dispatch(request):
        sent.append(request)
        payload = json.loads(request.content)
        actual_id = json.loads(payload["messages"][1]["content"])["candidates"][0]["id"]
        if failure == "network":
            raise httpx.ConnectError("simulated connection error", request=request)
        if failure == "model":
            return reply(request, '{"selected_ids":[]}', model="unexpected")
        if failure == "refusal":
            return reply(request, "", choices=[{"finish_reason": "content_filter", "message": {}}])
        content = {"unknown": json.dumps({"selected_ids": ["a" * 64]}),
                   "duplicate": json.dumps({"selected_ids": [actual_id, actual_id]}),
                   "malformed": "{", "extra": '{"selected_ids":[],"extra":true}',
                   "oversized": " " * 2050}[failure]
        return reply(request, content)

    with client_for(repo, llm_settings=SETTINGS, documentary_hosted=True,
                    documentary_provider=GroqProvider(SETTINGS, transport=httpx.MockTransport(dispatch))) as client:
        _, url, draft = source_draft(client, case)
        preview = assert_response(client.post(url + "/hosted/preview"), 200)
        result = assert_response(client.post(url + "/hosted", json=consent(preview)), 200)
        assert result["provider_state"] == "hosted_withheld" and result["generation"] == "source_only"
        assert result["observations"] == draft["observations"] and not result["preferred_ids"]
        assert len(sent) == 1
        assert client.post(url + "/hosted", json=consent(preview)).status_code == 409


@pytest.mark.parametrize("change", ["prompt", "schema", "expiry", "revoked_before", "revoked_during"])
def test_hosted_revalidates_approval_and_source(setup, monkeypatch, change):
    from backend import document_investigation as investigation

    repo, (case, _, _), _ = setup
    sent = []
    entered, resume = Event(), Event()

    async def dispatch(request):
        sent.append(request)
        entered.set()
        assert await asyncio.to_thread(resume.wait, 10)
        return reply(request, '{"selected_ids":[]}')

    with client_for(repo, llm_settings=SETTINGS, documentary_hosted=True,
                    documentary_provider=GroqProvider(SETTINGS, transport=httpx.MockTransport(dispatch))) as client:
        filing, url, _ = source_draft(client, case)
        preview = assert_response(client.post(url + "/hosted/preview"), 200)
        if change == "revoked_during":
            with ThreadPoolExecutor() as executor:
                future = executor.submit(client.post, url + "/hosted", json=consent(preview))
                try:
                    assert entered.wait(10)
                    assert_response(client.delete(filing), 200)
                finally:
                    resume.set()
                assert future.result().status_code in (404, 409)
            assert len(sent) == 1
            return
        if change == "prompt":
            monkeypatch.setattr(investigation, "SYSTEM", "changed body")
        elif change == "schema":
            monkeypatch.setattr(investigation, "FORMAT", {**investigation.FORMAT, "changed": True})
        elif change == "expiry":
            now = investigation.monotonic()
            monkeypatch.setattr(investigation, "monotonic", lambda: now + 301)
        else:
            assert_response(client.delete(filing), 200)
        assert client.post(url + "/hosted", json=consent(preview)).status_code in (404, 409)
        assert not sent


def test_documentary_shares_reservations_cooldown_and_cancellation():
    async def exercise():
        settings = replace(SETTINGS, groq_tokens_per_minute=3000)
        briefs = BriefService(settings, object())
        budget = estimate("system", '{"candidates":[]}', settings, 1, 1, False)
        reserved = budget.estimated_total_tokens
        started = asyncio.Event()

        class Transport:
            async def complete(self, body):
                if body == b"cancel":
                    started.set()
                    await asyncio.Future()
                if body == b"rate":
                    raise BriefError(429, "provider_rate_limit", "quota", 20)
                return ProviderResult('{"selected_ids":[]}', usage=BriefUsage(prompt_tokens=50, completion_tokens=5, total_tokens=55))

        async def prepare(body):
            return budget, body, Transport()

        await briefs.complete_documentary(lambda: prepare(b"ok"))
        assert [tokens for _, tokens in briefs.reservations] == [55]
        task = asyncio.create_task(briefs.complete_documentary(lambda: prepare(b"cancel")))
        await started.wait()
        with pytest.raises(BriefError, match="already being generated"):
            await briefs.generate(True, None)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert sum(value for _, value in briefs.reservations) == reserved + 55
        briefs.reservations = deque()
        with pytest.raises(BriefError) as rate:
            await briefs.complete_documentary(lambda: prepare(b"rate"))
        assert rate.value.status == 429 and briefs.status().cooldown_seconds > 0
        assert sum(value for _, value in briefs.reservations) == reserved
        with pytest.raises(BriefError, match="cooldown"):
            await briefs.generate(True, None)

    asyncio.run(exercise())
