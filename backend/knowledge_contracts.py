"""D2 release schema and read-only retrieval contracts."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .document_contracts import CalendarDate
from .lexical_contracts import Digest

Key = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$")]
Label = Annotated[str, Field(min_length=1, max_length=300)]
Basis = Literal["Standalone", "Consolidated"]
Status = Literal["applicable", "not_applicable", "applicability_unknown", "ambiguous_applicability",
                 "source_unavailable", "historical_edition_unavailable", "rights_restricted", "stale_or_revoked"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rights(StrictModel):
    source_storage: bool
    text_storage: bool
    indexing: bool
    display_excerpt: bool
    redistribute: bool
    hosted: Literal[False]
    review_reference: Label


class Locator(StrictModel):
    clause: Key
    page: int = Field(ge=1, le=200)
    page_sha256: Digest
    start: int = Field(ge=0, lt=64000)
    end: int = Field(gt=0, le=64000)
    excerpt_sha256: Digest
    related: list[Key] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def interval(self):
        if not 0 < self.end - self.start <= 4500:
            raise ValueError("The whole provision must fit the excerpt bound.")
        return self


class Edition(StrictModel):
    instrument: Key
    edition_id: Key
    edition: Label
    amendment: Label | None = None
    supersedes: Key | None = None
    authority: Label
    url: Label
    source_sha256: Digest
    acquired_on: date
    published_on: date | None = None
    available_on: date | None = None
    effective_from: date | None = None
    effective_before: date | None = None
    transition_reference: Label
    review_reference: Label
    state: Literal["admitted", "pending_review", "withdrawn", "revoked"]
    rights: Rights
    jurisdiction: Key
    frameworks: list[Key] = Field(min_length=1, max_length=8)
    entity_types: list[Key] = Field(min_length=1, max_length=8)
    audit_contexts: list[Key] = Field(min_length=1, max_length=8)
    bases: list[Basis] = Field(min_length=1, max_length=2)
    listed: bool | None = None
    passages: list[Locator] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def coherent(self):
        keys = {p.clause for p in self.passages}
        by_clause = {p.clause: p for p in self.passages}
        if len(keys) != len(self.passages) or any(
            p.clause in p.related or not set(p.related) <= keys for p in self.passages
        ):
            raise ValueError("Duplicate or unresolved provision references.")
        if len({(p.page, p.page_sha256) for p in self.passages}) != len({p.page for p in self.passages}):
            raise ValueError("Conflicting representations of the same native page.")
        if any(set(by_clause[key].related) - {p.clause, *p.related} for p in self.passages for key in p.related):
            raise ValueError("Include all related qualifications in the reviewed context bundle.")
        if self.published_on and self.available_on and self.published_on > self.available_on:
            raise ValueError("Availability precedes publication.")
        if self.effective_from and self.effective_before and self.effective_from >= self.effective_before:
            raise ValueError("Invalid edition interval.")
        return self


class ReviewedContext(StrictModel):
    id: Key
    workspace: Key
    case_id: Key
    issuer_id: Key
    jurisdiction: Key
    framework: Key
    entity_type: Key
    audit_context: Key
    reporting_basis: Basis
    listed: bool
    period_start: date
    period_end: date
    cutoff: date
    facts_available_on: date
    evidence_reference: Label
    findings: dict[Key, Literal["applicable", "not_applicable", "applicability_unknown", "ambiguous_applicability"]] = Field(max_length=16)

    @model_validator(mode="after")
    def chronology(self):
        if not self.period_start <= self.period_end <= self.cutoff or self.facts_available_on > self.cutoff:
            raise ValueError("Reviewed facts or reporting period were unavailable at cutoff.")
        return self


class Release(StrictModel):
    format: Literal["d2-release-v1"]
    representation: Literal["pypdf-7.2.0-native-line-endings-v1"]
    editions: list[Edition] = Field(max_length=16)
    contexts: list[ReviewedContext] = Field(max_length=64)


class KnowledgeSource(StrictModel):
    instrument: str
    title: str
    authority: str
    official_url: str
    state: Literal["pending_review", "admitted", "withdrawn", "revoked", "rights_restricted"]
    edition: str | None = None
    available_on: CalendarDate | None = None
    effective_from: CalendarDate | None = None
    effective_before: CalendarDate | None = None


class KnowledgeContext(StrictModel):
    id: Key
    period_start: CalendarDate
    period_end: CalendarDate
    cutoff: CalendarDate
    reporting_basis: Basis
    framework: Key


class KnowledgeOverview(StrictModel):
    domain: Literal["D2"] = "D2"
    state: Literal["reviewed_release", "no_eligible_authority", "stale_or_revoked"]
    sources: list[KnowledgeSource]
    contexts: list[KnowledgeContext]


class KnowledgeQuery(StrictModel):
    context_id: Key | None = None
    query: str = Field(min_length=1, max_length=240)
    top_k: int = Field(default=5, ge=1, le=10)


class KnowledgeCitationRequest(StrictModel):
    context_id: Key
    corpus_id: Digest
    passage_id: Digest


class Quotation(Locator):
    excerpt: str


class KnowledgePassage(StrictModel):
    domain: Literal["D2"] = "D2"
    evidence_status: Literal["source_and_applicability_verified_relevance_unassessed"] = "source_and_applicability_verified_relevance_unassessed"
    claim_scope: Literal["authoritative_context_only"] = "authoritative_context_only"
    passage_id: Digest
    instrument: str
    edition_id: str
    edition: str
    authority: str
    official_url: str
    source_sha256: Digest
    effective_from: CalendarDate
    effective_before: CalendarDate | None
    citation: Quotation
    related_passages: list[Quotation]
    rank: int | None = None
    score: float | None = None


class ApplicabilityDecision(StrictModel):
    instrument: str
    state: Status
    reason: str


class KnowledgeResult(StrictModel):
    domain: Literal["D2"] = "D2"
    method: Literal["d2-fts5-bm25-v1"] = "d2-fts5-bm25-v1"
    state: Literal["matches", "no_match", "no_eligible_authority", "applicability_unknown", "stale_or_revoked"]
    corpus_id: Digest | None = None
    decisions: list[ApplicabilityDecision] = Field(default_factory=list)
    passages: list[KnowledgePassage] = Field(default_factory=list)
