"""Wire models for FastAPI. The financial engine continues to produce dictionaries."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .analysis import Issue
from .models import AmountIssue, CompanyCase, DocumentedAmount, DocumentedField, MarketEquity, SourceCell, Unit
from .workbooks import DirectMapping

Basis = Literal["Consolidated", "Standalone"]
Priority = Literal["High", "Moderate", "Low", "Insufficient data"]
CompanyType = Literal["unclassified", "public_manufacturing", "nonfinancial_nonmanufacturing", "financial"]
AltmanVariant = Literal["fal", "original", "nonmanufacturing"]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Health(WireModel):
    status: Literal["ok"]
    version: str


class FieldCatalog(WireModel):
    metadata: list[str]
    optional_metadata: list[str]
    financial: dict[str, str]
    documented: dict[DocumentedField, str]


class CompanyMetadata(WireModel):
    company: str
    symbol: str
    universe: Literal["Listed", "IPO"]
    sector: str


class StatementView(WireModel):
    fiscal_year: int
    basis: Basis
    source: str
    amounts: dict[str, float | None]
    amount_issues: dict[str, AmountIssue]
    currency: str
    end_month: int | None
    fiscal_start: date | None = Field(default=None, exclude_if=lambda value: value is None)
    fiscal_end: date | None = Field(default=None, exclude_if=lambda value: value is None)
    restated: bool
    provenance: dict[str, SourceCell]
    warnings: list[str]
    market_equity: MarketEquity | None
    documented_inputs: dict[DocumentedField, DocumentedAmount] = Field(default_factory=dict, exclude_if=lambda value: not value)


class CompanyView(CompanyMetadata):
    company_type: CompanyType
    altman_variant: AltmanVariant | None
    statements: list[StatementView]


class SignalValue(WireModel):
    value: float | None
    flagged: bool | None
    reason_code: Issue | None
    unavailable_reason: str | None


class Review(WireModel):
    priority: Priority
    review_score: int | None
    coverage: int
    flag_count: int


class CaseSummary(CompanyMetadata, Review):
    id: str
    synthetic: bool
    year: int
    m_score: float | None
    m_flagged: bool | None
    m_reason_code: Issue | None
    m_reason: str | None
    source: str
    prior_source: str | None
    signals: dict[str, SignalValue]


class FinancialInput(WireModel):
    field: str
    label: str
    year: int
    value: float | None
    filing: str | None
    status: Literal["available", "derived", "missing"]
    formula: str | None
    sources: list[SourceCell]
    missing_dependencies: list[str]
    reason_code: Issue | None
    reason: str | None


class Ratio(SignalValue):
    id: str
    label: str
    formula: str
    direction: Literal["above", "below"] | None
    threshold: float | None
    explanation: str
    unit: str
    contribution_reason_code: Issue | None = None
    coefficient: float = 0
    contribution: float | None = None
    inputs: list[FinancialInput] = []
    recommended_action: str = ""
    weight: float = 0


class BeneishResult(WireModel):
    score: float | None
    threshold: float
    flagged: bool | None
    intercept: float
    indices: list[Ratio]
    reason: str | None
    reason_code: Issue | None
    status: Literal["calculated", "incompatible_periods", "insufficient_inputs", "not_applicable"]


class AltmanResult(WireModel):
    variant: AltmanVariant | None
    model: str | None
    applicability: CompanyType | None
    status: Literal["not_configured", "not_applicable", "insufficient_inputs", "calculated"]
    score: float | None
    zone: str | None
    distress: float | None
    safe: float | None
    components: list[Ratio]
    reason: str | None
    reason_code: Issue | None
    market_equity: MarketEquity | None


class FinancialInterpretation(WireModel):
    code: str
    title: str
    message: str
    tone: Literal["potentially_favourable", "context", "review"]
    related_metrics: list[str]


ReceivablesScope = Literal["disclosed_intervals", "disclosed_closes", "closing_month"]


class ReceivablesComparison(WireModel):
    id: Literal["WS-RWQ-01"]
    methodology_id: str
    classification: Literal["descriptive"]
    formula: str
    unit: Literal["percentage_points"]
    value: float | None
    receivables_growth: float | None
    revenue_growth: float | None
    scope: ReceivablesScope | None
    reason_code: Issue | None
    reason: str | None
    inputs: list[FinancialInput]
    investigation_lead: bool


class Period(Review):
    year: int
    prior_year: int | None
    currency: str
    basis: Basis
    cfo: float | None
    pat: float | None
    warnings: list[str]
    beneish: BeneishResult
    altman: AltmanResult | None
    financial_inputs: list[FinancialInput]
    interpretations: list[FinancialInterpretation]
    receivables_comparison: ReceivablesComparison
    signals: list[Ratio]
    supplementary: list[Ratio]
    review_reason_code: Issue | None


class DigitFrequency(WireModel):
    digit: int
    count: int
    observed: float | None
    expected: float
    cumulative_gap: float | None


class Benford(WireModel):
    name: str
    source: str
    n: int
    excluded: int
    orders_of_magnitude: float | None
    suitable: bool
    reasons: list[str]
    reason: str | None
    reason_code: Issue | None
    statistic_reason_code: Issue | None
    non_finite_excluded: int
    statistic: float | None
    p_value: float | None
    critical: float | None
    alpha: float
    trials: int
    flagged: bool | None
    coursework_d: float | None
    coursework_cutoff: float | None
    coursework_counts: list[int] | None
    digits: list[DigitFrequency]


class AnnualDigits(WireModel):
    year: int
    result: Benford


class DigitHistory(WireModel):
    annual: list[AnnualDigits]
    years: list[int]
    pooled: Benford | None
    pool_reason: str | None
    pool_reason_code: Issue | None


class StatementDigit(WireModel):
    year: int
    source: SourceCell
    value: float | None
    reason: str | None
    reason_code: Issue | None


class Magnitude(WireModel):
    min: float
    max: float


class StatementDigits(WireModel):
    population: str
    statement: str
    basis: Basis
    currency: str
    years: list[int]
    files: list[str]
    included: int
    excluded: dict[str, int]
    entries: list[StatementDigit]
    result: Benford | None
    reasons: list[str]
    reason_code: Issue
    magnitude: Magnitude | None


class ReportingSeries(WireModel):
    id: str
    basis: Basis
    currency: str
    years: list[int]


class Analysis(WireModel):
    periods: list[Period]
    diagnostics: list[str]
    series: str
    benford: Benford | None
    digit_history: DigitHistory


class CaseDetail(WireModel):
    id: str
    synthetic: bool
    case: CompanyView
    analysis: Analysis
    series: list[ReportingSeries]


class ExcelPreview(WireModel):
    sheets: list[str]
    sheet: str
    headers: list[str]
    rows: list[list[str]]


class SourcePeriod(WireModel):
    year: int
    month: int | None
    fiscal_start: date | None = None
    fiscal_end: date | None = None
    cell: str | None = None
    restated: bool
    comparative: bool = False
    label: str
    unit: Unit | None
    currency: str | None
    basis: Basis | None
    position: int
    scope_conflict: bool = False


class LineMetadata(WireModel):
    basis: Basis | None = None
    currency: str | None = None
    unit: Unit | None = None
    mixed_units: bool = False
    mixed_currencies: bool = False
    mixed_bases: bool = False


class WorkbookBlock(WireModel):
    id: str
    file: str
    sheet: str
    header: int
    orientation: Literal["years_in_columns", "years_in_rows"]
    kind: str
    adapter: Literal["moneycontrol", "generic"]
    basis: Basis | None
    unit: Unit | None
    currency: str | None
    mixed_units: bool
    mixed_currencies: bool
    suggested_unit: Unit | None
    suggested_currency: str | None
    company: str | None
    periods: list[SourcePeriod]
    mapping: dict[str, int]
    ambiguous_fields: dict[str, list[int]] = Field(default_factory=dict)
    lines: dict[int, str]
    line_metadata: dict[int, LineMetadata]
    warnings: list[str]


class StagedPreview(WireModel):
    upload_id: str
    expires_in_seconds: int
    blocks: list[WorkbookBlock]


class StagedConfirmation(WireModel):
    upload_id: str
    mapping: DirectMapping


class ValidationProblem(WireModel):
    loc: list[str | int]
    msg: str
    type: str
    input: object = None
    ctx: dict[str, object] = {}
    reason_code: Issue | None = None


class ApiError(WireModel):
    detail: str | list[ValidationProblem]
    code: str | None = None


class RevisionField(WireModel):
    field: str
    label: str
    change: Literal["added", "removed", "modified", "evidence_changed", "unchanged", "unavailable"]
    previous: float | None
    current: float | None
    previous_source: SourceCell | None
    current_source: SourceCell | None
    previous_reason_code: AmountIssue | None
    current_reason_code: AmountIssue | None
    absolute_change: float | None
    percentage_change: float | None
    percentage_reason: Literal["current_unavailable", "missing_amount", "zero_baseline", "negative_baseline",
                               "non_finite", "numerical_underflow", "different_fiscal_close",
                               "different_fiscal_interval", "unavailable_input"] | None


class RevisionEntry(WireModel):
    revision_id: int
    archived_at: str
    previous: StatementView
    current: StatementView | None
    previous_reconciliation: list[str]
    current_reconciliation: list[str]
    fields: list[RevisionField]


class RevisionPage(WireModel):
    case_id: str
    series: str | None
    year: int | None
    items: list[RevisionEntry]
    next_before_id: int | None
