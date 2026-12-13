"""Typed source-only D3 investigation and expiring review contracts."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .brief_contracts import BriefBudget, BriefUsage
from .document_contracts import CalendarDate, ObjectId, Positive, ReviewedInput
from .lexical_contracts import Digest, LexicalCoverage, LexicalPassage, LexicalSource


Objective = Literal["audit_report_readback", "disclosed_business_risks", "management_highlights"]
ReportingBasis = Literal["Standalone", "Consolidated", "Issuer"]


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["filing_inspection", "current_operative", "historical"]
    version: Positive | None = None
    cutoff: CalendarDate | None = None
    reporting_basis: ReportingBasis
    objective: Objective
    generation: Literal["source_only", "mock", "hosted"] = "source_only"

    @model_validator(mode="after")
    def scope(self):
        if (self.objective == "audit_report_readback") == (self.reporting_basis == "Issuer"):
            raise ValueError("Use a reporting basis for auditor readback or issuer scope for business disclosures.")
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


class BusinessDisclosure(BaseModel):
    categories: list[Literal["profitability", "liquidity_financing", "debt_service", "project_execution", "cost_overruns",
                             "customer_concentration", "supply_chain", "market_competition", "regulatory_litigation",
                             "operational", "technology_cybersecurity", "use_of_proceeds", "strategic_initiative",
                             "reported_development"]]
    statement_form: Literal["reported_development", "management_forecast", "reported_counterevidence", "reported_mitigation",
                            "conditional_scenario", "mixed_or_unclear", "possible_future_risk", "historical_disclosure",
                            "reported_adverse_event", "current_disclosure"]
    explicit_impact: bool


class DocumentaryObservation(BaseModel):
    observation_id: Digest
    domain: Literal["D3"] = "D3"
    kind: Literal["report_scope", "opinion_passage", "basis_passage", "kam_opening", "business_risk", "management_highlight"]
    attribution: Literal["auditor_report_section", "issuer_disclosure"] = "auditor_report_section"
    evidence_status: Literal["attributable_source_observation"] = "attributable_source_observation"
    summary_label: str
    passage: LexicalPassage
    review: RecordedDocumentaryReview | None = None
    business: BusinessDisclosure | None = None


class DocumentaryProviderPreview(BaseModel):
    provider: Literal["groq"] = "groq"
    model: str
    state: Literal["provider_acceptance_pending"] = "provider_acceptance_pending"
    consent_required: Literal[True] = True
    transmission_enabled: bool = False
    packet_id: Digest
    candidate_ids: list[Digest]
    packet_bytes: int
    estimated_input_tokens: int
    sendable_budget: bool


class DocumentaryHostedPreview(BaseModel):
    approval_id: ObjectId
    packet_id: Digest
    request_id: Digest
    body_sha256: Digest
    outbound_json: str
    provider: Literal["groq"] = "groq"
    model: Literal["openai/gpt-oss-20b"] = "openai/gpt-oss-20b"
    response_mode: Literal["strict_schema"] = "strict_schema"
    reasoning_effort: Literal["low"] = "low"
    maximum_attempts: Literal[1] = 1
    purpose: Objective = "audit_report_readback"
    timeout_seconds: float
    expires_in_seconds: int
    budget: BriefBudget


class DocumentaryConsent(ReviewedInput):
    approval_id: ObjectId
    request_id: Digest
    body_sha256: Digest
    source_use_permitted: Literal[True]
    data_use_and_retention_acknowledged: Literal[True]
    account_limits_verified: Literal[True]


class DocumentaryHostedOutcome(BaseModel):
    request_id: Digest
    body_sha256: Digest
    usage: BriefUsage | None = None
    error_code: str | None = None
    cooldown_seconds: int | None = None


class InvestigationScope(BaseModel):
    case_id: str
    issuer_name: str
    filing_label: str
    document_type: str
    fiscal_start: CalendarDate | None
    fiscal_end: CalendarDate | None
    registered_basis: str | None
    reporting_basis: ReportingBasis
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
    objective: Objective = "audit_report_readback"
    evidence_method: Literal["audit-readback-1", "issuer-disclosure-1"] = "audit-readback-1"
    covered_sections: list[str] = Field(default_factory=list)
    authority_status: Literal["withheld"] = "withheld"
    generation: Literal["source_only", "mock", "hosted"]
    provider_state: Literal["offline_source_only", "mock", "mock_withheld", "hosted", "hosted_withheld"]
    preferred_ids: list[Digest]
    observations: list[DocumentaryObservation]
    limitations: list[str]
    hosted_preview: DocumentaryProviderPreview
    hosted_outcome: DocumentaryHostedOutcome | None = None
