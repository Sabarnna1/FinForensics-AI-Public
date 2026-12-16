"""Exact input and evidence binding contracts for integrated investigations."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .brief_contracts import BriefBudget, BriefEvidence, BriefScope, BriefUsage, FinancialBrief
from .document_contracts import IssuerLink, ObjectId, Positive, ReviewedInput, ScopeReview
from .investigation_contracts import InvestigationReport
from .lexical_contracts import Digest


class FilingSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    series_id: ObjectId
    version: Positive | None = None
    as_of: date | None = None

    @model_validator(mode="after")
    def exact(self):
        if (self.version is None) == (self.as_of is None):
            raise ValueError("Select one exact version or an operative cutoff.")
        return self


class IntegratedScope(BriefScope):
    model_config = ConfigDict(extra="forbid")
    filing: FilingSelection | None = None


class FiscalReconciliation(BaseModel):
    state: Literal["compatible", "financial_dates_missing", "filing_scope_incomplete", "period_mismatch", "basis_mismatch", "currency_mismatch"]
    message: str
    issuer: IssuerLink
    filing_version: int
    original_sha256: str
    filing_scope: ScopeReview
    financial_series: str
    financial_source_fingerprint: Digest
    fiscal_year: int
    fiscal_start: date | None
    fiscal_end: date | None
    end_month: int | None
    restated: bool
    financial_source: str


class IntegratedEvidence(BaseModel):
    case_id: str
    scope: IntegratedScope
    fingerprint: Digest
    financial_fingerprint: Digest
    financial_evidence_fingerprint: Digest
    contract: Literal["integrated-evidence-1"] = "integrated-evidence-1"
    state: Literal["integrated", "financial_only", "insufficient_documentary_evidence"]
    financial: BriefEvidence
    findings: FinancialBrief
    documents: list[InvestigationReport]
    relationship_status: Literal["not_evaluated", "evidence_unavailable"]
    limitations: list[str]


class SynthesisClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["investigation_question", "conditional_hypothesis", "alternative_explanation", "relationship", "trend"]
    text: str = Field(min_length=12, max_length=480)
    evidence_ids: list[str] = Field(min_length=1, max_length=4)
    relation: Literal["unresolved", "context", "potential_support", "potential_contrast", "potential_mitigation", "up", "down", "flat"]


class SynthesisSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    claims: list[SynthesisClaim] = Field(max_length=5)


class IntegratedPreview(BaseModel):
    approval_id: ObjectId
    request_id: Digest
    fingerprint: Digest
    body_sha256: Digest
    outbound_json: str
    budget: BriefBudget
    timeout_seconds: float
    maximum_attempts: Literal[1] = 1
    expiry_seconds: int


class IntegratedConsent(ReviewedInput):
    approval_id: ObjectId
    request_id: Digest
    body_sha256: Digest
    fingerprint: Digest
    source_use_permitted: Literal[True]
    data_use_and_retention_acknowledged: Literal[True]
    account_limits_verified: Literal[True]
    regenerate: bool = False
    store_draft: bool = False


class SynthesisResult(BaseModel):
    evidence: IntegratedEvidence
    mode: Literal["hosted_review_required", "injected_review_required", "source_only_fallback"]
    claims: list[SynthesisClaim]
    request_id: Digest
    body_sha256: Digest
    provider: Literal["groq"] = "groq"
    model: Literal["openai/gpt-oss-20b"] = "openai/gpt-oss-20b"
    reasoning_effort: Literal["low", "medium", "high"] | None = None
    usage: BriefUsage | None = None
    reason: str | None = None


class SaveIntegrated(ReviewedInput):
    scope: IntegratedScope
    fingerprint: Digest
    regenerate: bool = False


class IntegratedReview(ReviewedInput):
    claim_index: int = Field(ge=0, le=4)
    decision: Literal["source_checked", "insufficient", "rejected"]
    reviewer: str = Field(min_length=1, max_length=80)
    rationale: str = Field(min_length=1, max_length=500)
    supporting_ids: list[str] = Field(default_factory=list, max_length=8)
    contrary_ids: list[str] = Field(default_factory=list, max_length=8)


class ReviewRecord(BaseModel):
    review_id: int
    reviewed_at: str
    claim_index: int
    decision: Literal["source_checked", "insufficient", "rejected"]
    reviewer: str
    rationale: str
    supporting_ids: list[str]
    contrary_ids: list[str]


class IntegratedReportSummary(BaseModel):
    id: ObjectId
    version: int
    predecessor: ObjectId | None
    created_at: str
    state: Literal["source_checked_on_open", "current", "stale_or_withheld", "erased"]


class IntegratedReportVersion(BaseModel):
    report: IntegratedReportSummary
    delivery: Literal["created", "reused", "opened"] = "opened"
    evidence: IntegratedEvidence | None = None
    mode: Literal["source_only", "hosted_review_required", "injected_review_required"] | None = None
    claims: list[SynthesisClaim | None] = Field(default_factory=list)
    reviews: list[ReviewRecord] = Field(default_factory=list)
    usage: BriefUsage | None = None
    provider: str | None = None
    model: str | None = None
    reasoning_effort: Literal["low", "medium", "high"] | None = None


class SynthesisResponse(BaseModel):
    synthesis: SynthesisResult | None = None
    saved: IntegratedReportVersion | None = None


class IntegratedStatus(BaseModel):
    hosted_enabled: bool
    storage_available: bool
