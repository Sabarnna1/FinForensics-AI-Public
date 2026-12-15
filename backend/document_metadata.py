"""Local metadata suggestions from exact, eligible spans of existing native extraction."""

from collections import defaultdict
from hashlib import sha256
import re
from threading import BoundedSemaphore
from typing import Literal

from pydantic import BaseModel

from .chunk_splitter import TABLE_SECTIONS, is_contents, resembles_grid
from .document_storage import DocumentError
from .document_store import VERSION_WHERE, conflict
from .period_labels import DATE_TOKEN, HEADING_END, INTERIM, INTERVAL, disclosed_date
from .store_schema import STRUCTURE_VERSION
from .structure_parser import heading, lines
from .workbooks import currencies_in, units_in

PAGE_LIMIT = 48
PAGE_CHAR_LIMIT = 24_000
HEADING_WINDOW = 4096
FIELDS = ("legal_issuer", "document_type", "fiscal_year", "fiscal_start", "fiscal_end", "period_kind",
          "reporting_basis", "currency", "amount_unit", "publication_date", "auditor_signing_date", "filing_reference")
FieldName = Literal["legal_issuer", "document_type", "fiscal_year", "fiscal_start", "fiscal_end", "period_kind",
                    "reporting_basis", "currency", "amount_unit", "publication_date", "auditor_signing_date", "filing_reference"]
METHOD = "native_metadata_headings_v1"
COMPARATIVE = re.compile(r"\b(?:comparative|previous year|prior year|prior period)\b", re.I)
BASIS = re.compile(r"(?:report on (?:the audit of )?(?:the )?|audited )?"
                   r"(standalone|consolidated) financial statements(?:\s*\(audited\))?", re.I)
ISSUER = re.compile(r"(?:(?:legal )?issuer\s*:\s*|to the members of\s+)(.{2,125})", re.I)
ANNUAL_REPORT = re.compile(r"(?:integrated )?annual report(?:\s+(?:FY\s*)?(\d{4})(?:\s*[-–—/]\s*(\d{2}|\d{4}))?)?", re.I)
PERIOD_ENDED = re.compile(rf"(?:for the )?(?:reporting |financial )?period ended\s+({DATE_TOKEN})", re.I)
CLOCKS = {"publication_date": r"publication date|published on",
          "auditor_signing_date": r"auditor(?:'s|’s)?(?: report)? (?:signing date|signed on)"}


class MetadataAnchor(BaseModel):
    page: int
    start: int
    end: int
    page_sha256: str
    text: str


class MetadataValue(BaseModel):
    value: str
    sources: list[MetadataAnchor]


class MetadataSuggestion(BaseModel):
    field: FieldName
    state: Literal["explicit", "corroborated", "conflicting", "missing"]
    alternatives: list[MetadataValue]


class DocumentMetadataPreview(BaseModel):
    generation_id: str
    manifest_sha256: str
    original_sha256: str
    scope_review: int
    method: Literal["native_metadata_headings_v1"] = METHOD
    examined_pages: int
    page_limit_reached: bool
    suggestions: list[MetadataSuggestion]


def read_line(text):
    """Recognize whole metadata lines. Narrative dates and instructions have no effect."""
    label = " ".join(text.split()).removesuffix(".")
    if COMPARATIVE.search(label) or len(label) > 180:
        return
    if match := ISSUER.fullmatch(label):
        if re.search(r"\b(?:limited|ltd\.?|inc\.?|plc|llp)$", match[1], re.I):
            yield "legal_issuer", match[1]
    if match := ANNUAL_REPORT.fullmatch(label):
        yield "document_type", "annual_report"
        if match[1] and (not match[2] or (int(match[1]) + 1) % (10 ** len(match[2])) == int(match[2])):
            yield "fiscal_year", str(int(match[1]) + bool(match[2]))
    if match := BASIS.fullmatch(label):
        yield "reporting_basis", match[1].title()
    if (label.casefold().startswith(("currency:", "reporting currency:", "amounts in ", "figures in ", "inr ", "(inr "))
            and not re.search(r"\b(?:translated|conversion|equivalent)\b", label, re.I)):
        yield from (("currency", currency) for currency in sorted(currencies_in(label)))
        yield from (("amount_unit", unit) for unit in sorted(units_in(label)))
    if match := re.fullmatch(r"(?:filing|exchange) reference\s*:\s*([A-Za-z0-9][A-Za-z0-9./_-]{2,70})", label, re.I):
        yield "filing_reference", match[1]
    try:
        for field, pattern in CLOCKS.items():
            if match := re.fullmatch(rf"(?:{pattern})\s*:?\s+({DATE_TOKEN})", label, re.I):
                yield field, disclosed_date(match[1]).isoformat()
        if INTERIM.search(label):
            if re.fullmatch(rf"(?:for the )?(?:quarter|half[ -]year|(?:three|six|nine|3|6|9) months) ended\s+{DATE_TOKEN}", label, re.I):
                yield "period_kind", "interim"
            return
        if match := INTERVAL.fullmatch(label):
            start, end = disclosed_date(match["start"]), disclosed_date(match["end"])
            if start <= end:
                yield "fiscal_start", start.isoformat()
                yield "fiscal_end", end.isoformat()
                yield "fiscal_year", str(end.year)
                if re.match(r"for the (?:financial |fiscal )?year\b", label, re.I):
                    yield "period_kind", "annual"
        elif match := HEADING_END.fullmatch(label) or PERIOD_ENDED.fullmatch(label):
            end = disclosed_date(match[1])
            yield "fiscal_end", end.isoformat()
            yield "fiscal_year", str(end.year)
            if HEADING_END.fullmatch(label):
                yield "period_kind", "annual"
    except ValueError:
        return


def suggest(pages, withheld):
    found = defaultdict(dict)
    for page in pages:
        number = page["page_index"] + 1
        if page["status"] != "native" or number in withheld or "\ufffd" in page["text"]:
            continue
        rows = list(lines(page["text"]))
        if is_contents(rows) or resembles_grid(rows) or any(heading(row.text) in TABLE_SECTIONS for row in rows):
            continue
        for row in rows:
            for field, value in read_line(row.text):
                key = value.casefold() if field == "legal_issuer" else value
                record = found[field].setdefault(key, dict(value=value, sources=[]))
                if len(record["sources"]) < 3 and all(anchor["page"] != number for anchor in record["sources"]):
                    record["sources"].append(dict(page=number, start=row.start, end=row.end,
                                                  text=row.text, page_sha256=page["content_sha256"]))
    if set(found["reporting_basis"]) == {"Standalone", "Consolidated"}:
        values = found["reporting_basis"].values()
        found["reporting_basis"] = {"Both": dict(value="Both", sources=[item["sources"][0] for item in values])}
    results = []
    for field in FIELDS:
        values = list(found[field].values())
        state = ("missing" if not values else "conflicting" if len(values) > 1 else
                 "corroborated" if len(values[0]["sources"]) > 1 else "explicit")
        results.append(dict(field=field, state=state, alternatives=values[:5]))
    return results


class DocumentMetadata:
    def __init__(self, extractions, lexical, structure):
        self.extractions = extractions
        self.lexical = lexical
        self.structure = structure
        self.slot = BoundedSemaphore(2)

    def _context(self, con, case, series, version):
        store = self.extractions.store
        key, original = self.extractions._scope(con, case, series, version)
        self.lexical.inspection_version(con, key[:3], version)
        job = con.execute("SELECT * FROM document_extractions" + VERSION_WHERE + " AND active=1", key).fetchone()
        if not job or not job["manifest_sha256"] or job["state"] != "completed" or job["sha256"] != original["sha256"]:
            raise conflict("metadata_extraction_unavailable", "Review and activate native extraction for this filing to see metadata suggestions.")
        if self.extractions._manifest(con, job) != job["manifest_sha256"]:
            raise conflict("extraction_manifest_mismatch", "The reviewed extraction manifest could not be verified.")
        return key, original, job

    def preview(self, case, series, version):
        if not self.slot.acquire(blocking=False):
            raise DocumentError(429, "metadata_busy", "Metadata suggestions are busy. Try again shortly.")
        try:
            return self._preview(case, series, version)
        finally:
            self.slot.release()

    def _preview(self, case, series, version):
        store = self.extractions.store
        with store.connect() as con:
            _, original, job = self._context(con, case, series, version)
            withheld = set()
            if store.repository.schema_version >= STRUCTURE_VERSION:
                _, _, binding = self.structure._context(con, case, series, version, job["id"], None)
                current = con.execute("SELECT 1 FROM document_structures WHERE generation_id=? AND binding=?",
                                      (job["id"], binding)).fetchone()
                if current:
                    for item in con.execute("""SELECT page_index, json_extract(payload,'$.kind') AS kind,
                            json_extract(payload,'$.classification') AS classification FROM document_structure_items
                            WHERE generation_id=?""", (job["id"],)):
                        if item["kind"] in {"table", "cell"} or item["classification"] in TABLE_SECTIONS:
                            withheld.add(item["page_index"] + 1)
            pages = con.execute("""WITH candidates AS (
                SELECT page_index,status,text,content_sha256,
                    CASE WHEN page_index<4 THEN 0
                         WHEN lower(substr(text,1,?)) LIKE '%independent auditor%' THEN 1
                         WHEN lower(substr(text,1,?)) LIKE '%year ended%' OR
                              lower(substr(text,1,?)) LIKE '%period ended%' OR
                              lower(substr(text,1,?)) LIKE '%financial year from%' THEN 2 END AS priority
                FROM document_extraction_pages WHERE generation_id=? AND status='native' AND char_count<=?
                ) SELECT page_index,status,text,content_sha256 FROM candidates WHERE priority IS NOT NULL
                ORDER BY priority,page_index LIMIT ?""", (HEADING_WINDOW, HEADING_WINDOW, HEADING_WINDOW, HEADING_WINDOW,
                                                            job["id"], PAGE_CHAR_LIMIT, PAGE_LIMIT + 1)).fetchall()
        self.extractions._verify_original(original)
        selected = pages[:PAGE_LIMIT]
        for page in selected:
            if sha256(page["text"].encode()).hexdigest() != page["content_sha256"]:
                raise conflict("extraction_page_mismatch", "The native page no longer matches its reviewed fingerprint.")
        suggestions = suggest(selected, withheld)
        with store.connect() as con:
            _, latest, active = self._context(con, case, series, version)
            if (latest["review"], active["id"], active["last_activated_at"]) != (original["review"], job["id"], job["last_activated_at"]):
                raise conflict("metadata_source_changed", "The reviewed source changed. Request new metadata suggestions.")
        return dict(generation_id=job["id"], manifest_sha256=job["manifest_sha256"], original_sha256=original["sha256"],
                    scope_review=original["review"], examined_pages=len(selected), page_limit_reached=len(pages) > PAGE_LIMIT,
                    suggestions=suggestions)
