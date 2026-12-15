"""Reviewed issuer and filing metadata accepted by the local document registry."""

import re
from datetime import date
from typing import Annotated, Literal
from unicodedata import category

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, StringConstraints, model_validator

DocumentType = Literal["annual_report", "drhp", "rhp", "prospectus", "financial_statement", "exchange_filing"]
VersionKind = Literal["original", "revised", "restated", "corrigendum"]
Channel = Literal["issuer", "exchange", "regulator", "local"]
Action = Literal["publish", "withdraw", "reinstate"]
ObjectId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Positive = Annotated[int, Field(ge=1, le=2**63 - 1)]


def printable(value):
    if any(category(character).startswith("C") for character in value):
        raise ValueError("Use printable text without control characters.")
    return value


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160), AfterValidator(printable)]
Source = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500), AfterValidator(printable)]


def calendar_date(value):
    if type(value) is not date and (not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)):
        raise ValueError("Use a calendar date in YYYY-MM-DD format.")
    return value


CalendarDate = Annotated[date, BeforeValidator(calendar_date)]


def reviewed_confirmation(value):
    if value is not True:
        raise ValueError("Explicitly confirm the reviewed information.")
    return value


class ReviewedInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Annotated[Literal[True], BeforeValidator(reviewed_confirmation)]


class IssuerInput(ReviewedInput):
    legal_name: Label | None = None
    related_case: Label | None = None

    @model_validator(mode="after")
    def select_issuer(self):
        if (self.legal_name is None) == (self.related_case is None):
            raise ValueError("Provide a legal name or a previously linked case.")
        return self


class IssuerLink(BaseModel):
    issuer_id: ObjectId
    legal_name: str


class FilingScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fiscal_start: CalendarDate | None = None
    fiscal_end: CalendarDate | None = None
    reporting_basis: Literal["Standalone", "Consolidated", "Both"] | None = None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None

    @model_validator(mode="after")
    def fiscal_interval(self):
        if self.fiscal_start and self.fiscal_end and self.fiscal_start > self.fiscal_end:
            raise ValueError("The fiscal end must be on or after the fiscal start.")
        return self


class ScopeCorrection(ReviewedInput):
    scope: FilingScope
    metadata_generation: ObjectId | None = None
    expected_review: Positive | None = None

    @model_validator(mode="after")
    def suggestion_binding(self):
        if self.metadata_generation is not None and self.expected_review is None:
            raise ValueError("A metadata suggestion requires the scope review it was prepared against.")
        return self


class ScopeReview(FilingScope):
    review: int
    reviewed_at: str


class PublicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Channel = "local"
    receipt: Label | None = None
    source: Source | None = None
    publication_date: CalendarDate | None = None
    available_on: CalendarDate | None = None
    effective_on: CalendarDate | None = None
    reviewed: StrictBool = False

    @model_validator(mode="after")
    def review_clocks(self):
        if self.channel != "local" and not self.receipt:
            raise ValueError("Record the source receipt or a stable reference for this publication.")
        if self.reviewed and not (self.channel != "local" and self.source and self.available_on and self.effective_on):
            raise ValueError("Reviewed chronology requires an attributable source, availability and operative dates.")
        return self


class PublicationChange(ReviewedInput):
    action: Action
    publication: PublicationInput
    corrects_event: Positive | None = None
    withdrawal_event: Positive | None = None

    @model_validator(mode="after")
    def linkage(self):
        if (self.action == "reinstate") != (self.withdrawal_event is not None):
            raise ValueError("A reinstatement must reference the withdrawal it reverses.")
        return self


class FilingIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_type: DocumentType
    label: Label


class RegisterDocument(ReviewedInput):
    upload_id: ObjectId
    filing: FilingIdentity | None = None
    series_id: ObjectId | None = None
    supersedes: Positive | None = None
    version_kind: VersionKind = "original"
    scope: FilingScope = Field(default_factory=FilingScope)
    publication: PublicationInput = Field(default_factory=PublicationInput)

    @model_validator(mode="after")
    def filing_identity(self):
        if self.filing and self.series_id is None and self.supersedes is None and self.version_kind == "original":
            return self
        if self.filing is None and self.series_id and self.supersedes and self.version_kind != "original":
            return self
        raise ValueError("Review a new filing identity or specify the filing and version it replaces.")


class FilingKey(BaseModel):
    series_id: ObjectId
    version: int


class UploadPreview(BaseModel):
    upload_id: ObjectId
    status: Literal["staged"] = "staged"
    display_filename: str
    sha256: str
    byte_count: int
    page_count: int
    uploaded_at: str
    expires_at: int
    existing_registrations: list[FilingKey]


class DiscardedUpload(BaseModel):
    status: Literal["discarded"] = "discarded"


class FilingVersion(FilingKey):
    supersedes: int | None
    version_kind: VersionKind
    sha256: str
    display_filename: str | None
    uploaded_at: str
    registered_at: str
    deleted_at: str | None
    metadata_version: int
    byte_count: int
    page_count: int
    scope: ScopeReview
    status: Literal["registered", "deleted"]
    extraction_status: Literal["pending", "revoked", "queued", "running", "completed", "failed", "cancelled", "active"]


class FilingSeries(FilingIdentity):
    series_id: ObjectId
    latest_registered: FilingVersion


class DocumentPage(BaseModel):
    issuer: IssuerLink | None
    filings: list[FilingSeries]
    next_after: ObjectId | None
    max_file_bytes: int


class PublicationEvent(BaseModel):
    event_id: int
    action: Action
    channel: Channel
    receipt: str | None
    source: str | None
    publication_date: date | None
    available_on: date | None
    effective_on: date | None
    reviewed: bool
    recorded_at: str
    corrects_event: int | None
    withdrawal_event: int | None


class FilingDetail(FilingIdentity):
    issuer: IssuerLink
    filing: FilingVersion
    scope_history: list[ScopeReview]
    events: list[PublicationEvent]


class FilingHistory(FilingIdentity):
    versions: list[FilingVersion]


class OperativeFiling(BaseModel):
    as_of: date
    policy: Literal["filing-calendar-date-v1"] = "filing-calendar-date-v1"
    state: Literal["not_available", "publication_unknown", "ambiguous_chronology", "operative", "withdrawn", "revoked"]
    filing: FilingVersion | None = None


class DocumentDeletion(FilingKey):
    status: Literal["deleted"] = "deleted"
    original: Literal["removed", "retained_for_other_filing", "cleanup_pending"]


class DocumentCleanup(BaseModel):
    expired_uploads: int
    originals_removed: int
    temporary_files_removed: int
