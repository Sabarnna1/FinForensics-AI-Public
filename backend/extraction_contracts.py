"""Local generation and physical-page contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


PageStatus = Literal["native", "needs_review", "suspected_scan", "empty", "failed"]
PageWarning = Literal["little_native_text", "fragmented_lines", "unusual_glyphs", "parser_warning", "output_limit",
                      "page_parse_failed", "invalid_unicode"]


class WorkerPage(BaseModel):
    page_index: int = Field(ge=0)
    pdf_label: str | None = Field(max_length=128)
    status: PageStatus
    text: str = Field(max_length=64_000)
    warnings: list[PageWarning] = Field(max_length=5)
    processed_at: datetime
    elapsed_ms: int = Field(ge=0)


class ExtractionGeneration(BaseModel):
    id: str
    workspace: str
    issuer_id: str
    series_id: str
    version: int
    sha256: str
    engine: Literal["pypdf"] = "pypdf"
    engine_version: str
    config_hash: str
    state: Literal["queued", "running", "completed", "failed", "cancelled"]
    active: bool
    page_count: int
    processed: int
    attempted: int
    successfully_processed: int
    text_pages: int
    review_pages: int
    scan_pages: int
    empty_pages: int
    failed_pages: int
    unprocessed_pages: int
    warnings: list[PageWarning]
    created_at: str
    started_at: str | None
    finished_at: str | None
    last_activated_at: str | None
    error_code: str | None
    manifest_sha256: str | None
    config: dict[str, str | int]
    coverage: float


class ExtractionPage(BaseModel):
    workspace: str
    issuer_id: str
    series_id: str
    version: int
    sha256: str
    generation_id: str
    engine_version: str
    config_hash: str
    page_index: int
    page_number: int
    pdf_label: str | None
    status: PageStatus
    text: str
    normalized_text: str
    content_sha256: str
    char_count: int
    word_count: int
    warnings: list[PageWarning]
    processed_at: str
    elapsed_ms: int


class ExtractionPageSummary(BaseModel):
    page_number: int
    pdf_label: str | None
    status: PageStatus
    char_count: int
    warnings: list[PageWarning]


class ExtractionPageList(BaseModel):
    pages: list[ExtractionPageSummary]
    next_after: int | None
