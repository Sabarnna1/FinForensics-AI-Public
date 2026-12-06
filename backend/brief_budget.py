"""Local request sizing. Only the explicit setup command fetches the public tokenizer asset."""

import argparse
import hashlib
import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import tiktoken

from .brief_contracts import BriefBudget
from .brief_candidates import CandidateRegistry, build_registry
from .brief_evidence import input_facts, provider_input
from .providers import response_format

VOCAB_URL = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
VOCAB_SHA256 = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
FRAMING_ALLOWANCE = 128
# One consented Groq run reported +432 input tokens versus the local estimate. Round up the reserve.
GROQ_SEMANTIC_RESERVE = 448
DEFAULT_CACHE = Path(__file__).resolve().parents[1] / "data" / "tokenizer-cache"


def cache_directory():
    return os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(DEFAULT_CACHE))


@lru_cache(maxsize=1)
def offline_encoder():
    cache = cache_directory()
    if not cache:
        return None
    path = Path(cache) / hashlib.sha1(VOCAB_URL.encode()).hexdigest()
    try:
        if hashlib.sha256(path.read_bytes()).hexdigest() == VOCAB_SHA256:
            return tiktoken.get_encoding("o200k_harmony")
    except OSError:
        pass
    return None


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def estimate(system, user, settings, facts_count, original_count, compacted, *, format_=None):
    encoder = offline_encoder() if settings.model.startswith("openai/gpt-oss-") else None

    def tokens(value):
        return len(encoder.encode_ordinary(value)) if encoder else len(value.encode("utf-8"))

    document = json.loads(user)
    evidence = {key: document[key] for key in ("facts", "columns", "metrics", "notes", "cells", "trends") if key in document}
    if format_ is None and settings.provider == "groq":
        format_ = response_format(settings.response_mode)
    schema = format_.get("json_schema", {}).get("schema") if format_ else None
    system_tokens, user_tokens, schema_tokens = (
        tokens(system), tokens(user), tokens(compact_json(schema)) if schema is not None else 0)
    framing = FRAMING_ALLOWANCE
    if encoder and settings.provider == "groq" and document.get("semantic") == 1:
        framing += GROQ_SEMANTIC_RESERVE
    input_tokens = system_tokens + user_tokens + schema_tokens + framing
    completion = settings.completion_limit
    combined = input_tokens + completion
    target = settings.request_target
    return BriefBudget(tokenizer="o200k_harmony" if encoder else "utf8_upper_bound",
                       system_tokens=system_tokens, user_tokens=user_tokens, evidence_tokens=tokens(compact_json(evidence)),
                       schema_tokens=schema_tokens, framing_allowance=framing, estimated_input_tokens=input_tokens,
                       configured_completion_tokens=settings.output_tokens, completion_budget=completion,
                       estimated_total_tokens=combined, request_target=target, evidence_records=original_count,
                       sent_records=facts_count, compacted=compacted,
                       candidates=len(document.get("candidates", [])),
                       sendable=input_tokens <= settings.input_tokens and combined <= target)


@dataclass(frozen=True)
class BriefPlan:
    user: str
    visible_ids: frozenset[str]
    budget: BriefBudget
    registry: CandidateRegistry


def plan_brief(system, evidence, settings):
    for level in range(3):
        user, registry = build_registry(evidence, provider_input(evidence, level=level))
        ids = frozenset(row["id"] for row in input_facts(user))
        budget = estimate(system, user, settings, len(ids), len(evidence.facts), compacted=level > 0)
        if budget.sendable:
            break
    return BriefPlan(user, ids, budget, registry)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-tokenizer", action="store_true", required=True)
    parser.parse_args()
    if not cache_directory():
        parser.error("Choose a writable TIKTOKEN_CACHE_DIR.")
    tiktoken.get_encoding("o200k_harmony")
    print("GPT-OSS public tokenizer vocabulary is cached.")
