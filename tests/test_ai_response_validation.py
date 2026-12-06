import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import brief_candidates, brief_service
from backend.brief_contracts import MAX_SELECTED_CANDIDATES
from backend.main import create_app
from backend.providers import BriefError, GroqProvider, Settings


PRIVATE_OUTPUT = "synthetic sensitive provider material"
USAGE = {"prompt_tokens": 3600, "completion_tokens": 224, "total_tokens": 3824,
         "completion_tokens_details": {"reasoning_tokens": 19}}
QUOTA_HEADERS = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "3953"}


def completion(message, finish="stop"):
    return httpx.Response(200, headers=QUOTA_HEADERS, json={
        "choices": [{"finish_reason": finish, "message": message}], "usage": USAGE,
    })


@pytest.fixture
def generate(tmp_path):
    def run(reply, *, mode="strict_schema", expected_calls=1):
        settings = Settings(enabled=True, api_key="synthetic-key-for-mock-transport", response_mode=mode,
                            groq_request_tokens=20_000, groq_tokens_per_minute=20_000)
        calls = []

        def intercept(request):
            calls.append(1)
            payload = json.loads(request.content)
            anchor = json.loads(payload["messages"][1]["content"])["candidates"][0][0]
            return reply({"selected_ids": [anchor]}, anchor)

        provider = GroqProvider(settings, transport=httpx.MockTransport(intercept))
        with TestClient(create_app(tmp_path / "brief.sqlite3", llm_settings=settings, brief_provider=provider)) as client:
            case = client.get("/api/cases").json()[0]
            path = "/api/cases/" + case["id"]
            series = client.get(path).json()["analysis"]["series"]
            response = client.post(path + "/ai-brief", json=dict(
                synthetic=True, series=series, start=case["year"], end=case["year"], consent=True))
        assert len(calls) == expected_calls
        assert response.headers["cache-control"] == "no-store"
        assert settings.api_key not in response.text and PRIVATE_OUTPUT not in response.text
        return response

    return run


def assert_rejection(response, stage, rule, path, finish="stop"):
    assert response.status_code == 502
    failure = response.json()
    assert failure["code"] == "invalid_brief" and "brief" not in failure
    diagnostic = failure["diagnostic"]
    assert (diagnostic["stage"], diagnostic["rule"], diagnostic.get("field_path")) == (stage, rule, path)
    assert diagnostic["finish_reason"] == finish
    assert diagnostic["budget"]["sendable"]
    assert diagnostic["quota"]["remaining_tokens"] == 3953
    assert diagnostic["usage"]["total_tokens"] == 3824 and diagnostic["usage"]["reasoning_tokens"] == 19
    return diagnostic


@pytest.mark.parametrize(("message", "stage", "rule", "path"), [
    ({}, "provider_envelope", "missing_content", "$.choices[0].message.content"),
    ({"content": None}, "provider_envelope", "missing_content", "$.choices[0].message.content"),
    ({"content": " \n"}, "provider_envelope", "missing_content", "$.choices[0].message.content"),
    ({"content": [PRIVATE_OUTPUT]}, "provider_envelope", "invalid_content_type", "$.choices[0].message.content"),
    (None, "provider_envelope", "invalid_message", "$.choices[0].message"),
    ({"content": "{" + PRIVATE_OUTPUT}, "json_decode", "invalid_json", "$"),
    ({"content": "{}"}, "wire_schema", "missing_required_field", "$.selected_ids"),
])
def test_normal_finish_does_not_guarantee_valid_content(generate, message, stage, rule, path):
    assert_rejection(generate(lambda *_: completion(message)), stage, rule, path)


@pytest.mark.parametrize(("replacement", "stage", "rule", "path"), [
    ({"findings": []}, "wire_schema", "missing_required_field", "$.selected_ids"),
    ({"selected_ids": None}, "wire_schema", "wrong_type", "$.selected_ids"),
    ({"selected_ids": [None]}, "wire_schema", "wrong_type", "$.selected_ids[0]"),
    ({"selected_ids": []}, "local_constraints", "too_few_items", "$.selected_ids"),
    ({"selected_ids": [PRIVATE_OUTPUT], PRIVATE_OUTPUT: PRIVATE_OUTPUT}, "wire_schema",
     "unexpected_field", "$.<unrecognized field>"),
])
def test_nested_contract_errors_expose_only_whitelisted_paths(generate, replacement, stage, rule, path):
    assert_rejection(generate(lambda *_: completion({"content": json.dumps(replacement)})), stage, rule, path)


def test_schema_permits_more_findings_than_the_local_contract(generate):
    def reply(_selection, anchor):
        return completion({"content": json.dumps({"selected_ids": [anchor] * (MAX_SELECTED_CANDIDATES + 1)})})

    assert_rejection(generate(reply), "local_constraints", "too_many_items", "$.selected_ids")


@pytest.mark.parametrize("mode", ["strict_schema", "json_object"])
@pytest.mark.parametrize(("id_choice", "stage", "rule"), [
    ("prose", "wire_schema", "wrong_type"),
    ("concern", "wire_schema", "unexpected_field"),
    ("unknown", "candidate_selection", "unknown_candidate_id"),
    ("duplicate", "candidate_selection", "duplicate_candidate_id"),
])
def test_both_modes_reject_fabrication_and_financial_instructions(generate, mode, id_choice, stage, rule):
    def reply(output, anchor):
        if id_choice == "concern":
            output["key_concerns"] = [{"intent": "up", "evidence_ids": ["FY2025.CFO"]}]
        else:
            next_id = {"prose": {"text": PRIVATE_OUTPUT}, "unknown": PRIVATE_OUTPUT, "duplicate": anchor}[id_choice]
            output["selected_ids"].append(next_id)
        return completion({"content": json.dumps(output)})

    path = "$.key_concerns" if id_choice == "concern" else "$.selected_ids[1]"
    diagnostic = assert_rejection(generate(reply, mode=mode), stage, rule, path)
    assert diagnostic["response_mode"] == mode
    if stage == "candidate_selection":
        assert diagnostic["withheld_candidates"] == 2


@pytest.mark.parametrize(("finish", "safe_finish", "rule", "path"), [
    ("length", "length", "completion_limit", "$.choices[0].finish_reason"),
    ("tool_calls", "tool_calls", "unexpected_finish_reason", "$.choices[0].finish_reason"),
    (PRIVATE_OUTPUT, "unknown", "unexpected_finish_reason", "$.choices[0].finish_reason"),
    ("content_filter", "content_filter", "provider_refusal", None),
])
def test_unexpected_completion_rejected_before_parsing_brief(generate, finish, safe_finish, rule, path):
    response = generate(lambda *_: completion({"content": PRIVATE_OUTPUT}, finish))
    assert_rejection(response, "completion", rule, path, safe_finish)


def test_invalid_http_envelope_json_is_distinct_from_failed_brief_json():
    provider = GroqProvider(Settings(), transport=httpx.MockTransport(
        lambda _request: httpx.Response(200, headers=QUOTA_HEADERS, text=PRIVATE_OUTPUT)))
    with pytest.raises(BriefError) as caught:
        asyncio.run(provider.generate("instructions", "{}"))
    diagnostic = caught.value.diagnostic
    assert (diagnostic.stage, diagnostic.rule, diagnostic.field_path) == ("provider_envelope", "invalid_json", "$")
    assert diagnostic.finish_reason is None and diagnostic.quota.remaining_tokens == 3953
    assert PRIVATE_OUTPUT not in diagnostic.model_dump_json()


@pytest.mark.parametrize(("failure", "stage", "rule"), [
    ("exception", "rendering", "rendering_failed"),
    ("overlength", "response_contract", "text_too_long"),
])
def test_rendered_output_is_checked_and_its_errors_stay_sanitized(generate, monkeypatch, failure, stage, rule):
    def render(*_args):
        if failure == "exception":
            raise RuntimeError(PRIVATE_OUTPUT)
        return PRIVATE_OUTPUT * 100

    monkeypatch.setattr(brief_candidates, "render_claim", render)
    response = generate(lambda *_: None, expected_calls=0)
    assert response.status_code == 502
    diagnostic = response.json()["diagnostic"]
    assert diagnostic["stage"] == stage
    assert diagnostic["rule"] == ("candidate_rendering_failed" if failure == "exception" else rule)
    assert "usage" not in diagnostic and "quota" not in diagnostic


def test_prompt_specifies_ids_as_the_only_generation_task():
    prompt = brief_service.SYSTEM_PROMPT
    assert '{"selected_ids":["example-id"]}' in prompt
    assert f"1 to {MAX_SELECTED_CANDIDATES}" in prompt
    assert "zero-based indexes of its supporting fact rows" in prompt
    assert "Do not invent IDs, amounts, citations or text." in prompt
