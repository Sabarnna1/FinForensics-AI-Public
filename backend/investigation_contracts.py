"""Typed source-only D3 investigation and expiring review contracts."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .document_contracts import CalendarDate, Positive, ReviewedInput
from .lexical_contracts import Digest, LexicalCoverage, LexicalPassage, LexicalSource


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["filing_inspection", "current_operative", "historical"]
    version: Positive | None = None
    cutoff: CalendarDate | None = None
    reporting_basis: Literal["Standalone", "Consolidated"]
    objective: Literal["audit_report_readback"]
    generation: Literal["source_only", "mock", "hosted"] = "source_only"

    @model_validator(mode="after")
    def scope(self):
        if self.mode == "filing_inspection" and self.version is not None and self.cutoff is None:
            return self
        if self.mode == "historical" and self.cutoff is not None and self.version is None:
            return self
        if self.mode == "current_operative" and self.version is None and self.cutoff is None:
            return self
        raise ValueError("Choose an exact inspection version, current operative filing or verified historical cutoff.")


class InvestigationReview(ReviewedInput):
    packet_id: Digest
    decision: Literal["reviewed", "rejected", "insufficient"]
    rationale: Literal["source_and_qualifications_checked", "scope_or_attribution_uncertain", "text_incomplete", "conflicting_evidence", "irrelevant"]
    contrary_ids: list[Digest] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def consistent(self):
        if ((self.decision == "reviewed") != (self.rationale == "source_and_qualifications_checked")
                or len(set(self.contrary_ids)) != len(self.contrary_ids)):
            raise ValueError("Provide a consistent decision with distinct contrary evidence IDs.")
        return self


class RecordedDocumentaryReview(BaseModel):
    decision: Literal["reviewed", "rejected", "insufficient"]
    rationale: str
    contrary_ids: list[Digest]
    reviewed_at: str


class DocumentaryObservation(BaseModel):
    observation_id: Digest
    domain: Literal["D3"] = "D3"
    kind: Literal["report_scope", "opinion_passage", "basis_passage", "kam_opening"]
    attribution: Literal["auditor_report_section"] = "auditor_report_section"
    evidence_status: Literal["attributable_source_observation"] = "attributable_source_observation"
    summary_label: str
    passage: LexicalPassage
    review: RecordedDocumentaryReview | None = None


class DocumentaryProviderPreview(BaseModel):
    provider: Literal["groq"] = "groq"
    model: str
    state: Literal["provider_acceptance_pending"] = "provider_acceptance_pending"
    consent_required: Literal[True] = True
    transmission_enabled: Literal[False] = False
    packet_id: Digest
    candidate_ids: list[Digest]
    packet_bytes: int
    estimated_input_tokens: int
    sendable_budget: bool


class InvestigationScope(BaseModel):
    case_id: str
    issuer_name: str
    filing_label: str
    document_type: str
    fiscal_start: CalendarDate | None
    fiscal_end: CalendarDate | None
    registered_basis: str | None
    reporting_basis: Literal["Standalone", "Consolidated"]
    mode: Literal["filing_inspection", "current_operative", "historical"]
    effective_cutoff: CalendarDate | None


class InvestigationReport(BaseModel):
    report_id: str | None = None
    packet_id: Digest
    corpus_id: Digest
    state: Literal["source_only_draft", "insufficient_evidence"]
    scope: InvestigationScope
    source: LexicalSource
    coverage: LexicalCoverage
    objective: Literal["audit_report_readback"] = "audit_report_readback"
    evidence_method: Literal["audit-readback-1"] = "audit-readback-1"
    authority_status: Literal["withheld"] = "withheld"
    generation: Literal["source_only", "mock"]
    provider_state: Literal["offline_source_only", "mock", "mock_withheld"]
    preferred_ids: list[Digest]
    observations: list[DocumentaryObservation]
    limitations: list[str]
    hosted_preview: DocumentaryProviderPreview
