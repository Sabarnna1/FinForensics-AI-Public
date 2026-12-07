"""Contracts for opt-in interpretation of deterministic financial evidence."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .analysis import Issue
from .contracts import ApiError, Basis, ReceivablesScope, WireModel
from .models import Unit


MAX_FINDING_CITATIONS = 8
MAX_SECTION_FINDINGS = 5
MAX_SELECTED_CANDIDATES = 12
ResponseMode = Literal["strict_schema", "json_object"]
ReportMode = Literal["hosted", "mock", "deterministic"]


class BriefScope(WireModel):
    synthetic: bool
    series: str = Field(min_length=1, max_length=32)
    start: int = Field(ge=1900, le=2199)
    end: int = Field(ge=1900, le=2199)


class BriefRequest(BriefScope):
    consent: bool = Field(strict=True)


class BriefReportQuery(BriefScope):
    limit: int = Field(default=20, ge=1, le=50)
    before_id: int | None = Field(default=None, ge=1)


class BriefStatus(WireModel):
    enabled: bool
    configured: bool
    provider: str
    model: str | None
    hosted: bool
    message: str
    cooldown_seconds: int = 0
    response_mode: ResponseMode | None = None
    report_history: bool = False


class BriefSource(WireModel):
    year: int
    file: str
    sheet: str
    cell: str
    label: str
    unit: Unit


class ReceivablesLead(WireModel):
    methodology_id: str
    prior_year: int
    scope: ReceivablesScope
    receivables_growth: float
    revenue_growth: float


class EvidenceFact(WireModel):
    id: str
    year: int | None
    label: str
    value: float | None
    unit: str | None
    status: Literal["observation", "flagged", "unavailable", "context", "favourable", "warning"]
    reason_code: Issue | None = None
    note: str | None = None
    review_operator: Literal[">", "<"] | None = None
    review_threshold: float | None = None
    sources: list[BriefSource] = Field(default_factory=list)
    receivables_lead: ReceivablesLead | None = Field(default=None, exclude_if=lambda value: value is None)


class EvidenceTrend(WireModel):
    previous_id: str
    current_id: str
    direction: Literal["up", "down", "flat", "unavailable"]
    change: float | None
    change_pct: float | None
    signs: str | None
    limitation: str | None = None


class BriefEvidence(WireModel):
    company: str
    sector: str
    synthetic: bool
    basis: Basis
    currency: str
    years: list[int]
    facts: list[EvidenceFact]
    trends: list[EvidenceTrend] | None = None


class CitedFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=700)
    evidence_ids: list[str] = Field(min_length=1, max_length=MAX_FINDING_CITATIONS)


class FinancialBrief(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    executive_summary: CitedFinding
    key_concerns: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)
    favourable_observations: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)
    historical_trends: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)
    earnings_quality: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)
    financial_distress: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)
    alternative_explanations: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)
    data_limitations: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)
    investigation_questions: list[CitedFinding] = Field(max_length=MAX_SECTION_FINDINGS)


class CandidateSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    selected_ids: list[str] = Field(min_length=1, max_length=MAX_SELECTED_CANDIDATES)


class BriefCoverage(WireModel):
    available_candidates: int
    selected_candidates: int
    supplemented_sections: list[str]


class BriefUsage(WireModel):
    prompt_tokens: int | None = Field(ge=0)
    completion_tokens: int | None = Field(ge=0)
    total_tokens: int | None = Field(ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)


class BriefReportSummary(BriefScope):
    id: int
    case_id: str
    basis: Basis
    currency: str
    years: list[int]
    version: int
    previous_report_id: int | None
    created_at: datetime
    deleted_at: datetime | None
    report_mode: ReportMode
    provider: str | None
    model: str | None
    response_mode: ResponseMode | None
    financial_method_version: str | None
    benford_method_version: str | None
    prompt_version: str | None
    candidate_contract_version: str | None
    validation_contract_version: str | None
    freshness: Literal["fresh", "stale", "withheld"]
    validation_status: Literal["validated", "withheld"]
    review_status: Literal["unreviewed"]
    usage: BriefUsage | None = None
    duration_ms: int | None = None


class FinancialBriefReport(WireModel):
    brief: FinancialBrief
    evidence: BriefEvidence
    coverage: BriefCoverage
    report: BriefReportSummary | None = None
    delivery: Literal["generated", "reopened"] | None = None


class DeterministicBrief(FinancialBriefReport):
    report_kind: Literal["deterministic"] = "deterministic"


class BriefBudget(WireModel):
    tokenizer: Literal["o200k_harmony", "utf8_upper_bound"]
    system_tokens: int
    user_tokens: int
    evidence_tokens: int
    schema_tokens: int
    framing_allowance: int
    estimated_input_tokens: int
    configured_completion_tokens: int
    completion_budget: int
    estimated_total_tokens: int
    request_target: int
    evidence_records: int
    sent_records: int
    compacted: bool
    sendable: bool
    candidates: int = 0


class ProviderQuota(WireModel):
    retry_after: int | None = None
    limit_tokens: int | None = None
    remaining_tokens: int | None = None
    reset_tokens_seconds: float | None = None
    remaining_requests: int | None = None
    reset_requests_seconds: float | None = None


class CitationDiagnostic(WireModel):
    section: str
    finding_number: int
    rule: Literal["blank_finding", "unknown_id", "id_not_transmitted", "duplicate_id",
                  "missing_concern_anchor", "missing_favourable_anchor"]
    invalid_ids: list[str]
    expected_ids: list[str]
    cited_categories: dict[str, str]
    required_support: str


class SemanticDiagnostic(WireModel):
    section: str
    finding_number: int
    rule: Literal["unsupported_intent", "incompatible_evidence", "unavailable_trend", "trend_mismatch", "threshold_mismatch"]
    evidence_ids: list[str]
    required_support: str


class ProviderRejection(WireModel):
    code: str | None = None
    error_type: str | None = None
    parameter: str | None = None
    message: str
    failed_generation: Literal["invalid_json", "json_object", "non_object_json", "too_large"] | None = None


class BriefDiagnostics(WireModel):
    kind: str
    stage: Literal["provider_transport", "provider_http", "provider_envelope", "completion", "json_decode",
                   "wire_schema", "local_constraints", "evidence", "financial_semantics", "rendering",
                   "response_contract", "response_safety", "candidate_selection"] | None = None
    rule: str | None = None
    field_path: str | None = None
    response_mode: ResponseMode | None = None
    withheld_candidates: int | None = None
    upstream_status: int | None = None
    finish_reason: str | None = None
    quota: ProviderQuota | None = None
    usage: BriefUsage | None = None
    cooldown_seconds: int | None = None
    budget: BriefBudget | None = None
    citation: CitationDiagnostic | None = None
    semantic: SemanticDiagnostic | None = None
    provider_error: ProviderRejection | None = None


class BriefApiError(ApiError):
    diagnostic: BriefDiagnostics | None = None


class BriefResponse(FinancialBriefReport):
    provider: str
    model: str
    prompt_version: str
    duration_ms: int
    usage: BriefUsage | None
    budget: BriefBudget
    quota: ProviderQuota | None = None
    response_mode: ResponseMode | None = None
    document_evidence_reviewed: Literal[False] = False


class BriefReportHistory(WireModel):
    reports: list[BriefReportSummary]
    next_before_id: int | None = None


class SavedBrief(WireModel):
    report: BriefReportSummary
    payload: BriefResponse | DeterministicBrief | None


class BriefReportReuse(WireModel):
    report: BriefReportSummary | None = None
