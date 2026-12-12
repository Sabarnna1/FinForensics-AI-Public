"""Typed local D3 lexical search and citation contracts."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .document_contracts import CalendarDate, Positive
from .structure_parser import FAMILIES


Section = Literal[*FAMILIES]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class LexicalSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["filing_inspection", "as_of"]
    version: Positive | None = None
    as_of: CalendarDate | None = None
    section: Section | None = None

    @model_validator(mode="after")
    def exact_scope(self):
        if self.mode == "filing_inspection" and self.version is not None and self.as_of is None:
            return self
        if self.mode == "as_of" and self.as_of is not None and self.version is None:
            return self
        raise ValueError("Use an exact filing version for inspection or an as-of date for operative retrieval.")


class LexicalQuery(LexicalSelection):
    query: str = Field(min_length=1, max_length=240)
    top_k: int = Field(default=10, ge=1, le=20)


class LexicalCitationRequest(LexicalSelection):
    corpus_id: Digest
    chunk_id: Digest


class LexicalSource(BaseModel):
    workspace: str
    issuer_id: str
    series_id: str
    version: int
    original_sha256: Digest
    generation_id: str
    extraction_config_hash: Digest
    manifest_sha256: Digest
    structure_binding: Digest
    structure_digest: Digest
    scope_review: int
    temporal_mode: Literal["filing_inspection", "operative_at_cutoff"]
    as_of: CalendarDate | None
    config: dict[str, str | int]


class LexicalCoverage(BaseModel):
    pages_considered: int
    source_spans: int
    chunks: int
    excluded_pages: dict[str, int]
    excluded_spans: dict[str, int]
    excluded_codepoints: dict[str, int]
    withheld_table_page_count: int


class LexicalSpan(BaseModel):
    page: int
    start: int
    end: int
    page_sha256: Digest
    status: Literal["native"]
    flags: list[str]


class LexicalHeading(BaseModel):
    ordinal: int
    classification: Section
    text: str
    page: int
    start: int
    end: int
    page_sha256: Digest


class LexicalPassage(BaseModel):
    chunk_id: Digest
    ordinal: int
    content_sha256: Digest
    text: str
    spans: list[LexicalSpan]
    headings: list[LexicalHeading]
    score: float | None = None
    claim_scope: Literal["narrative_only"] = "narrative_only"


class LexicalReadiness(BaseModel):
    state: Literal["not_prepared", "ready", "empty_corpus", "source_not_ready", "unverified_chronology", "not_operative", "migration_required"]
    reason: str | None = None
    source: LexicalSource | None = None
    coverage: LexicalCoverage | None = None
    corpus_id: Digest | None = None
    eligible_chunks: int = 0
    eligible_bytes: int = 0
    sections: list[Section] = Field(default_factory=list)
    method: str


class LexicalResult(LexicalReadiness):
    state: Literal["matches", "no_match", "empty_corpus"]
    items: list[LexicalPassage]


class LexicalCitation(BaseModel):
    source: LexicalSource
    corpus_id: Digest
    passage: LexicalPassage
