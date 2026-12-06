import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.brief_contracts import FinancialBrief
from backend.main import create_app
from backend.providers import BriefError, GroqProvider, Settings, completion_payload, strict_format, wire_schema
from scripts.probe_groq import legacy_wire_schema


def previous_v3_schema(ids):
    def strip(node):
        if isinstance(node, dict):
            return {key: strip(value) for key, value in node.items()
                    if key not in {"title", "minLength", "maxLength", "minItems", "maxItems"}}
        if isinstance(node, list):
            return [strip(value) for value in node]
        return node

    schema = strip(FinancialBrief.model_json_schema())
    schema["$defs"]["CitedFinding"]["properties"]["evidence_ids"]["items"]["enum"] = ids
    return schema


@pytest.mark.parametrize("count", [1, 58, 85])
def test_legacy_probe_uses_the_previous_groq_wire_shape_recursively(count):
    ids = [f"FY2026.CHECK.{index}" for index in range(1, count + 1)]
    user = json.dumps({"semantic": 1, "columns": ["id", "value"], "facts": [[id_, None] for id_ in ids]})

    def handle(request):
        wire = json.loads(request.content)
        assert wire["model"] == "openai/gpt-oss-20b"
        assert wire["max_completion_tokens"] == 1500 and wire["reasoning_effort"] == "low"
        response_format = wire["response_format"]
        assert response_format["type"] == "json_schema"
        spec = response_format["json_schema"]
        assert spec["strict"] is True and spec["name"] == "financial_brief"
        schema = spec["schema"]
        assert schema == legacy_wire_schema(user) == previous_v3_schema(ids)

        def walk(node, *, root=False):
            if "$ref" in node:
                assert set(node) == {"$ref"}
                ref = node["$ref"]
                assert ref == "#/$defs/CitedFinding"
                walk(schema["$defs"][ref.rsplit("/", 1)[1]])
            elif node["type"] == "object":
                assert set(node) == {"type", "properties", "required", "additionalProperties"} | ({"$defs"} if root else set())
                assert node["additionalProperties"] is False
                assert node["required"] == list(node["properties"])
                for child in node["properties"].values():
                    walk(child)
                if root:
                    assert list(node["$defs"]) == ["CitedFinding"]
                    for child in node["$defs"].values():
                        walk(child)
            elif node["type"] == "array":
                assert set(node) == {"type", "items"}
                walk(node["items"])
            else:
                assert node["type"] == "string" and set(node) <= {"type", "enum"}
                if "enum" in node:
                    assert node["enum"] == ids
                    assert len(node["enum"]) == len(set(node["enum"]))

        walk(schema, root=True)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})

    settings = Settings()
    provider = GroqProvider(settings, transport=httpx.MockTransport(handle))
    payload = completion_payload(settings, "system", user, strict_format("financial_brief", legacy_wire_schema(user)))
    asyncio.run(provider.complete(payload))


@pytest.mark.parametrize("mode", ["strict_schema", "json_object"])
def test_production_wire_contract_is_fixed_and_compact(mode):
    def handle(request):
        body = json.loads(request.content)
        assert set(body) == {"model", "messages", "reasoning_effort", "max_completion_tokens", "response_format"}
        assert body["model"] == "openai/gpt-oss-20b" and body["reasoning_effort"] == "low"
        assert body["max_completion_tokens"] == 1500
        fmt = body["response_format"]
        if mode == "json_object":
            assert fmt == {"type": "json_object"}
        else:
            assert fmt == strict_format("financial_candidate_selection", wire_schema())
            schema = fmt["json_schema"]["schema"]
            assert schema == {"type": "object", "additionalProperties": False, "required": ["selected_ids"],
                              "properties": {"selected_ids": {"type": "array", "items": {"type": "string"}}}}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})

    provider = GroqProvider(Settings(response_mode=mode), transport=httpx.MockTransport(handle))
    asyncio.run(provider.generate("Select IDs as JSON", "{}"))


@pytest.mark.parametrize(("error", "kind", "status", "expected_code", "expected_parameter"), [
    ({"code": "invalid_json_schema", "message": "Invalid JSON schema: private case 123", "type": "invalid_request_error",
      "param": "response_format.json_schema.schema"}, "provider_schema_rejected", 502,
     "invalid_json_schema", "response_format.json_schema.schema"),
    ({"code": "json_validate_failed", "message": "Failed to generate JSON: private case 123",
      "failed_generation": "private case 123", "param": "response_format"}, "provider_generation_failed", 502,
     "json_validate_failed", "response_format"),
    ({"code": "unsupported_parameter", "message": "private case 123", "param": "reasoning_effort"},
     "provider_parameter_rejected", 502, "unsupported_parameter", "reasoning_effort"),
    ({"code": "context_length_exceeded", "message": "private case 123"},
     "provider_request_too_large", 422, "context_length_exceeded", None),
    ({"code": "private case 123", "type": "private case 123", "message": "private case 123",
      "param": "response_format.json_schema.private case 123"}, "provider_bad_request", 502, None, None),
])
def test_groq_http_400_classification_never_reflects_raw_details(error, kind, status, expected_code, expected_parameter):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(400, headers={"x-ratelimit-remaining-tokens": "3845"}, json={"error": error})

    provider = GroqProvider(Settings(api_key="private case 123"), transport=httpx.MockTransport(handle))
    with pytest.raises(BriefError) as caught:
        asyncio.run(provider.generate("system", "{}"))
    failure = caught.value
    assert failure.code == failure.diagnostic.kind == kind
    assert failure.status == status and failure.diagnostic.upstream_status == 400
    assert failure.diagnostic.stage == "provider_http"
    assert failure.diagnostic.quota.remaining_tokens == 3845
    assert failure.diagnostic.provider_error.code == expected_code
    assert failure.diagnostic.provider_error.parameter == expected_parameter
    if error.get("type") == "invalid_request_error":
        assert failure.diagnostic.provider_error.error_type == "invalid_request_error"
    assert "private case 123" not in str(failure) + failure.diagnostic.model_dump_json()
    assert failure.retry_after is None and len(calls) == 1


@pytest.mark.parametrize("content", [b"not JSON", b"x" * 33_000])
def test_groq_http_400_non_json_or_oversized_error_is_generic(content):
    transport = httpx.MockTransport(lambda request: httpx.Response(400, content=content))
    with pytest.raises(BriefError) as caught:
        asyncio.run(GroqProvider(Settings(), transport=transport).generate("system", "{}"))
    assert caught.value.diagnostic.kind == "provider_bad_request"
    assert caught.value.diagnostic.provider_error.code is None


def test_hosted_400_api_response_contains_only_safe_diagnostics(tmp_path):
    request_count = []
    private = "nonpublic response payload"
    settings = Settings(enabled=True, api_key="mock-only-placeholder",
                        groq_request_tokens=20_000, groq_tokens_per_minute=20_000)

    def respond(request):
        request_count.append(request)
        return httpx.Response(400, json={"error": {"code": "json_validate_failed", "param": "response_format",
            "message": "Failed to generate JSON. " + private, "failed_generation": private}})

    provider = GroqProvider(settings, transport=httpx.MockTransport(respond))
    with TestClient(create_app(tmp_path / "provider-error.sqlite3", llm_settings=settings, brief_provider=provider)) as client:
        case = client.get("/api/cases").json()[0]
        path = f"/api/cases/{case['id']}"
        series = client.get(path).json()["analysis"]["series"]
        response = client.post(path + "/ai-brief", json=dict(
            synthetic=True, series=series, start=case["year"], end=case["year"], consent=True))
    assert response.status_code == 502 and response.headers["cache-control"] == "no-store"
    diagnostic = response.json()["diagnostic"]
    assert diagnostic["stage"] == "provider_http" and diagnostic["upstream_status"] == 400
    assert diagnostic["budget"]["sendable"]
    assert diagnostic["provider_error"]["code"] == "json_validate_failed"
    assert private not in response.text and settings.api_key not in response.text
    assert len(request_count) == 1
