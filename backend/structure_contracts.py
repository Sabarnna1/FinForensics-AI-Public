"""Source locations refer to half-open Python Unicode code-point offsets in original page text."""
from typing import Literal

from pydantic import BaseModel, Field

from .document_contracts import ReviewedInput, Source
from .extraction_contracts import PageStatus


class TextSpan(BaseModel):
    start: int
    end: int
    text: str


class LocatedAmount(BaseModel):
    table_id: int
    row: TextSpan
    column: TextSpan
    basis: TextSpan
    units: TextSpan
    period_end: str
    period_kind: Literal["as at", "year ended"]
    currency: str
    scale: str
    decimal_value: str


class AmountPreview(BaseModel):
    token: TextSpan


class StructureItem(BaseModel):
    ordinal: int
    kind: Literal["section", "table", "cell"]
    classification: str
    page_number: int
    end_page: int
    pdf_label: str | None = None
    page_digest: str
    page_status: PageStatus
    source: TextSpan
    parent: int | None = None
    amount: LocatedAmount | None = Field(default=None, description="Source-associated candidate. Numeric evidence requires a supported cell and an explicit review in the current binding.")
    raw_previews: list[AmountPreview] = Field(default_factory=list, description="Raw page tokens for navigation only. They carry no verified row, period, currency, scale or amount association.")
    assessment: Literal["candidate", "supported", "ambiguous"]
    limitation: str | None = None
    reviewed_at: str | None = None
    rationale: str | None = None


class StructureView(BaseModel):
    workspace: str
    issuer_id: str
    series_id: str
    version: int
    sha256: str
    generation_id: str
    config_hash: str
    manifest_sha256: str
    scope_review: int
    engine_version: str
    method: str
    binding: str
    temporal_mode: Literal["filing_inspection", "operative_at_cutoff"]
    as_of: str | None
    state: Literal["ready", "stale", "not_generated"]
    page_count: int
    native_pages: int
    review_pages: int
    scan_pages: int
    empty_pages: int
    failed_pages: int
    item_count: int
    warnings: list[str]
    items: list[StructureItem]
    next_after: int | None


class LocationReview(ReviewedInput):
    binding: str = Field(pattern=r"^[0-9a-f]{64}$")
    rationale: Source
