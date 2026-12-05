"""Async hosted and offline adapters. A future local adapter can implement the protocol."""

import asyncio
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import ceil
from typing import Protocol

import httpx

from .brief_contracts import BriefDiagnostics, BriefStatus, BriefUsage, FinancialBrief, ProviderQuota, ProviderRejection

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b"


class BriefError(Exception):
    def __init__(self, status, code, message, retry_after=None, *, diagnostic=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.retry_after = retry_after
        self.diagnostic = diagnostic


def invalid_output(kind="invalid_structure", *, finish=None, quota=None, usage=None):
    messages = {
        "output_truncated": "Groq stopped at the completion limit. Try a shorter analysis range.",
        "invalid_citation": "The generated brief cited unsupported evidence or used a citation in the wrong section.",
        "provider_refusal": "Groq did not complete the brief.",
    }
    return BriefError(502, "invalid_brief", messages.get(kind, "Groq returned an invalid structured brief."),
                      diagnostic=BriefDiagnostics(kind=kind, finish_reason=finish, quota=quota, usage=usage))


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    provider: str = field(default="groq", repr=False)
    model: str = field(default=DEFAULT_MODEL, repr=False)
    api_key: str = field(default="", repr=False)
    input_tokens: int = 24000
    output_tokens: int = 1500
    timeout: float = 20
    retries: int = 1
    groq_request_tokens: int = 7000
    groq_tokens_per_minute: int = 8000

    @property
    def request_target(self):
        return min(self.groq_request_tokens, self.groq_tokens_per_minute) if self.provider == "groq" else self.input_tokens + self.output_tokens

    @property
    def completion_limit(self):
        return min(self.output_tokens, self.request_target // 3) if self.provider == "groq" else self.output_tokens

    @classmethod
    def from_env(cls):
        def bounded(name, default, minimum, maximum, parse=int):
            try:
                value = parse(os.getenv(name, str(default)))
                return value if minimum <= value <= maximum else default
            except ValueError:
                return default

        return cls(
            enabled=os.getenv("LLM_ENABLED", "false").strip().lower() in {"true", "1"},
            provider=os.getenv("LLM_PROVIDER", "groq").strip().lower(),
            model=os.getenv("GROQ_MODEL", "").strip() or DEFAULT_MODEL,
            api_key=os.getenv("GROQ_API_KEY", "").strip(),
            input_tokens=bounded("LLM_MAX_INPUT_TOKENS", 24000, 1000, 60000),
            output_tokens=bounded("LLM_MAX_OUTPUT_TOKENS", 1500, 256, 8192),
            timeout=bounded("LLM_TIMEOUT_SECONDS", 20, 1, 60, float),
            retries=bounded("LLM_MAX_RETRIES", 1, 0, 2),
            groq_request_tokens=bounded("GROQ_MAX_REQUEST_TOKENS", 7000, 1500, 100000),
            groq_tokens_per_minute=bounded("GROQ_TOKENS_PER_MINUTE", 8000, 1500, 1000000),
        )

    def status(self):
        provider = self.provider if self.provider in {"groq", "mock"} else "unsupported"
        # Expose only an ordinary model identifier, never arbitrary environment text.
        valid_model = bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,100}", self.model))
        valid_model = valid_model and not self.model.lower().startswith(("gsk_", "sk-")) and (
            not self.api_key or self.api_key not in self.model
        )
        model = "offline-mock" if provider == "mock" else self.model if provider == "groq" and valid_model else None
        valid_key = bool(re.fullmatch(r"[!-~]+", self.api_key))
        configured = self.enabled and (provider == "mock" or bool(provider == "groq" and valid_key and model))
        if not self.enabled:
            message = "AI interpretation is disabled."
        elif not configured:
            message = "Set a supported provider, model and server credentials where required."
        else:
            message = "Offline mock ready." if provider == "mock" else "Groq is configured. Connectivity and quota are checked on generation."
        return BriefStatus(enabled=self.enabled, configured=configured, provider=provider, model=model,
                           hosted=provider == "groq", message=message)


@dataclass
class ProviderResult:
    text: str
    usage: BriefUsage | None = None
    quota: ProviderQuota | None = None


class AnalystBriefProvider(Protocol):
    async def generate(self, system: str, user: str) -> ProviderResult: ...


def wire_schema(user=None):
    # Keep the v3 Groq response shape independent of API DTOs and local semantic validation.
    citation = {"type": "string"}
    if user is not None:
        from .brief_evidence import input_facts

        try:
            ids = list(dict.fromkeys(row["id"] for row in input_facts(user)))
        except (ValueError, KeyError, TypeError):
            ids = []
        if ids:
            citation["enum"] = ids
    finding_ref = {"$ref": "#/$defs/CitedFinding"}
    sections = {name: finding_ref if name == "executive_summary" else {"items": finding_ref, "type": "array"}
                for name in FinancialBrief.model_fields}
    return {
        "$defs": {"CitedFinding": {
            "additionalProperties": False,
            "properties": {"text": {"type": "string"}, "evidence_ids": {"items": citation, "type": "array"}},
            "required": ["text", "evidence_ids"], "type": "object",
        }},
        "additionalProperties": False, "properties": sections, "required": list(sections), "type": "object",
    }


def retry_seconds(value):
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return ceil(max(0, min(86400, seconds))) if seconds == seconds else None


def reset_seconds(value):
    if not value or len(value) > 32:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return min(86400, float(value))
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)", value)
    if not parts or "".join(number + unit for number, unit in parts) != value:
        return None
    scales = {"ms": .001, "s": 1, "m": 60, "h": 3600, "d": 86400}
    return min(86400, sum(float(number) * scales[unit] for number, unit in parts))


def provider_quota(headers):
    def amount(name):
        value = headers.get(name, "")
        return int(value) if re.fullmatch(r"[0-9]{1,12}", value) else None

    quota = ProviderQuota(retry_after=retry_seconds(headers.get("retry-after")),
                          limit_tokens=amount("x-ratelimit-limit-tokens"),
                          remaining_tokens=amount("x-ratelimit-remaining-tokens"),
                          reset_tokens_seconds=reset_seconds(headers.get("x-ratelimit-reset-tokens")),
                          remaining_requests=amount("x-ratelimit-remaining-requests"),
                          reset_requests_seconds=reset_seconds(headers.get("x-ratelimit-reset-requests")))
    return quota if any(value is not None for value in quota.model_dump().values()) else None


def parse_usage(data):
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None

    def tokens(mapping, key):
        value = mapping.get(key) if isinstance(mapping, dict) else None
        return value if type(value) is int and value >= 0 else None

    return BriefUsage(prompt_tokens=tokens(usage, "prompt_tokens"), completion_tokens=tokens(usage, "completion_tokens"),
                      total_tokens=tokens(usage, "total_tokens"),
                      reasoning_tokens=tokens(usage.get("completion_tokens_details"), "reasoning_tokens"))


async def read_provider_error(response):
    """Read bounded error metadata in memory. The returned values are untrusted."""
    body = bytearray()
    async for part in response.aiter_bytes():
        if len(body) + len(part) > 32_768:
            return {}
        body.extend(part)
    try:
        document = json.loads(body)
        error = document.get("error") if isinstance(document, dict) else None
        if isinstance(error, dict):
            return {field: error[field] for field in ("code", "message", "type", "param")
                    if isinstance(error.get(field), str)}
    except (ValueError, RecursionError):
        pass
    return {}


def error_markers(error):
    return " ".join(error.get(field, "").lower() for field in ("code", "message", "type"))


def bad_request_detail(error):
    """Report known codes, parameters and message classes without echoing provider text."""
    schema_codes = {"invalid_json_schema", "invalid_schema", "schema_validation_failed"}
    generation_codes = {"json_validate_failed", "json_validation_failed", "structured_output_generation_failed"}
    size_codes = {"context_length_exceeded", "request_too_large"}
    known_codes = schema_codes | generation_codes | size_codes | {
        "invalid_request_error", "invalid_request", "bad_request", "unsupported_parameter",
        "invalid_parameter", "invalid_value", "model_not_found", "model_decommissioned",
    }
    code = error.get("code", "").lower()
    error_type = error.get("type", "").lower()
    parameter = error.get("param", "")
    schema_keys = {"type", "json_schema", "name", "strict", "schema", "$defs", "CitedFinding", "properties",
                   "required", "additionalProperties", "items", "text", "evidence_ids", "enum", *FinancialBrief.model_fields}
    parts = parameter.split(".")
    if parameter not in {"response_format", "model", "reasoning_effort", "max_completion_tokens", "messages"} and not (
        1 < len(parts) <= 14 and parts[0] == "response_format" and set(parts[1:]) <= schema_keys
    ):
        parameter = ""
    marker = error.get("message", "").lower()
    has_size_error = any(term in marker for term in ("context_length_exceeded", "request too large", "reduce your message size"))
    has_generation_error = any(term in marker for term in ("failed to generate json", "failed to generate structured output",
                                                             "generated output failed validation"))
    has_schema_error = any(term in marker for term in ("invalid json schema", "invalid schema", "schema is invalid",
                                                        "schema validation failed", "must be a valid json schema"))
    explicit_class = code in (size_codes | generation_codes | schema_codes)
    if code in size_codes or (not explicit_class and has_size_error):
        kind, message = "provider_request_too_large", "Groq reported that the request exceeds its size or context limit."
    elif code in generation_codes or (not explicit_class and has_generation_error):
        kind, message = "provider_generation_failed", "Groq reported a failure while generating output that matches the response format."
    elif code in schema_codes or has_schema_error:
        kind, message = "provider_schema_rejected", "Groq reported that the request's structured-output schema failed validation."
    elif parameter:
        kind, message = "provider_parameter_rejected", "Groq reported a problem with the indicated request parameter."
    else:
        kind, message = "provider_bad_request", "Groq returned a bad request without enough safe detail to identify the cause."
    return kind, ProviderRejection(
        code=code if code in known_codes else None,
        error_type=error_type if error_type in {"invalid_request_error", "invalid_request", "bad_request"} else None,
        parameter=parameter or None, message=message,
    )


class GroqProvider:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.transport = transport

    async def generate(self, system, user):
        settings = self.settings
        payload = {
            "model": settings.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_completion_tokens": settings.completion_limit,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "financial_brief", "strict": True, "schema": wire_schema(user),
            }},
        }
        if settings.model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}:
            payload["reasoning_effort"] = "low"
        async with httpx.AsyncClient(timeout=settings.timeout, trust_env=False, transport=self.transport,
                                    follow_redirects=False, headers={"Authorization": f"Bearer {settings.api_key}"}) as client:
            for attempt in range(settings.retries + 1):
                try:
                    async with asyncio.timeout(settings.timeout):
                        return await self._request(client, payload)
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    if attempt == settings.retries:
                        raise BriefError(503, "provider_unreachable", "Could not connect to Groq.") from None
                    await asyncio.sleep(0.25 * 2**attempt)
                except (TimeoutError, httpx.TimeoutException):
                    raise BriefError(504, "provider_timeout", "Groq timed out. Try again when ready.") from None
                except httpx.HTTPError:
                    raise BriefError(503, "provider_unreachable", "Communication with Groq failed.") from None

    async def _request(self, client, payload):
        async with client.stream("POST", GROQ_URL, json=payload) as response:
            quota = provider_quota(response.headers)
            status = response.status_code
            if response.status_code == 429:
                waits = [quota.retry_after] if quota else []
                kind = "upstream_quota_unknown"
                marker = error_markers(await read_provider_error(response))
                categories = (
                    (r"\b(?:tpd|tokens per day)\b", "upstream_daily_token_limit"),
                    (r"\b(?:rpd|requests per day)\b", "upstream_daily_request_limit"),
                    (r"\b(?:rpm|requests per minute)\b", "upstream_request_window"),
                    (r"\b(?:tpm|tokens per minute)\b", "upstream_token_window"),
                )
                kind = next((label for pattern, label in categories if re.search(pattern, marker)), kind)
                if quota and quota.remaining_requests == 0:
                    kind = "upstream_daily_request_limit" if kind in {"upstream_quota_unknown", "upstream_daily_request_limit"} else "upstream_multiple_limits"
                    waits.append(quota.reset_requests_seconds)
                if quota and quota.remaining_tokens == 0:
                    kind = "upstream_token_window" if kind in {"upstream_quota_unknown", "upstream_token_window"} else "upstream_multiple_limits"
                    waits.append(quota.reset_tokens_seconds)
                if quota and kind == "upstream_daily_request_limit":
                    waits.append(quota.reset_requests_seconds)
                if quota and (kind == "upstream_token_window" or kind == "upstream_quota_unknown" and not any(waits)):
                    waits.append(quota.reset_tokens_seconds)
                wait = ceil(max((value for value in waits if value), default=60))
                explanations = {
                    "upstream_daily_request_limit": "Groq reports that its daily request allowance is exhausted.",
                    "upstream_daily_token_limit": "Groq reports that its daily token allowance is exhausted.",
                    "upstream_request_window": "Groq reports that its per-minute request allowance is exhausted.",
                    "upstream_token_window": "Groq reports that its per-minute token allowance is exhausted.",
                    "upstream_multiple_limits": "Groq reported more than one quota constraint.",
                }
                raise BriefError(429, "provider_rate_limit",
                                 explanations.get(kind, "Groq returned HTTP 429 without identifying the exhausted quota."),
                                 wait, diagnostic=BriefDiagnostics(kind=kind, upstream_status=429, quota=quota))
            if status in {401, 403}:
                raise BriefError(503, "provider_auth", "Groq rejected the credentials or model permissions.",
                                 diagnostic=BriefDiagnostics(kind="provider_auth", upstream_status=status, quota=quota))
            if status in {400, 413}:
                kind, detail = bad_request_detail(await read_provider_error(response))
                if status == 413 or kind == "provider_request_too_large":
                    raise BriefError(422, "provider_request_too_large", "Groq rejected the request size. Select fewer fiscal years or lower the request target.",
                                     diagnostic=BriefDiagnostics(kind="provider_request_too_large", upstream_status=status,
                                                                 quota=quota, provider_error=detail if status == 400 else None))
                raise BriefError(502, kind, detail.message,
                                 diagnostic=BriefDiagnostics(kind=kind, upstream_status=status, quota=quota, provider_error=detail))
            if not response.is_success:
                raise BriefError(503, "provider_rejected", "Groq rejected the request. Check that the configured model supports strict structured output.",
                                 diagnostic=BriefDiagnostics(kind="provider_rejected", upstream_status=status, quota=quota))
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > 256_000:
                    raise invalid_output(quota=quota)
                body.extend(chunk)
        try:
            data = json.loads(body)
            usage = parse_usage(data)
            choice = data["choices"][0]
            message = choice["message"]
            finish = choice["finish_reason"]
            if finish == "length":
                raise invalid_output("output_truncated", finish="length", quota=quota, usage=usage)
            if finish != "stop" or message.get("refusal"):
                safe_finish = finish if finish in ("stop", "content_filter", "tool_calls") else "unknown"
                raise invalid_output("provider_refusal", finish=safe_finish, quota=quota, usage=usage)
            if not isinstance(message.get("content"), str):
                raise invalid_output(finish="stop", quota=quota, usage=usage)
            return ProviderResult(message["content"], usage, quota)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise invalid_output(quota=quota) from None


class MockProvider:
    async def generate(self, system, user):
        from .brief_evidence import input_facts

        facts = input_facts(user)
        anchor = facts[0]["id"]
        semantic = json.loads(user).get("semantic") == 1

        def matching(status, text):
            return [{"text": text, "evidence_ids": [item["id"]]} for item in
                    [item for item in facts if item["status"] == status][:2]]

        return ProviderResult(json.dumps({
            "executive_summary": {"text": "review" if semantic else "Offline mock. Inspect the cited deterministic evidence before reaching a conclusion.",
                                  "evidence_ids": [anchor]},
            "key_concerns": matching("flagged", "review" if semantic else "Review this deterministic screening flag in the underlying filing."),
            "favourable_observations": matching("favourable", "favourable_context" if semantic else "A potentially favourable observation depends on the reported context."),
            "historical_trends": [], "earnings_quality": [], "financial_distress": [], "alternative_explanations": [],
            "data_limitations": matching("unavailable", "unavailable" if semantic else "This calculation is unavailable for the selected inputs."),
            "investigation_questions": [{"text": "review" if semantic else "Which filing disclosures explain the cited result?", "evidence_ids": [anchor]}],
        }))


def create_provider(settings):
    if not settings.status().configured:
        return None
    return GroqProvider(settings) if settings.provider == "groq" else MockProvider()
