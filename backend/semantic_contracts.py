"""Typed readiness and search responses for optional local semantic retrieval."""

from typing import Literal

from .lexical_contracts import Digest, LexicalPassage, LexicalReadiness


class SemanticReadiness(LexicalReadiness):
    state: Literal["disabled", "unavailable", "migration_required", "not_prepared", "preparing", "ready",
                   "empty_corpus", "source_not_ready", "unverified_chronology", "not_operative", "stale", "failed"]
    model: str
    revision: str
    dimensions: Literal[384]
    configuration_id: Digest
    embedded_chunks: int = 0
    can_prepare: bool = False


class SemanticResult(SemanticReadiness):
    state: Literal["candidates", "empty_corpus"]
    items: list[LexicalPassage]
