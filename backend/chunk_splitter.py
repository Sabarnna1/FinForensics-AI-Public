"""Conservative narrative splitting over reviewed, immutable native page text."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import re

from .structure_parser import FINANCIAL, heading, lines

METHOD = "section-narrative-1"
REPRESENTATION = "native-page-codepoints-v1"
JOIN = "\n\n"
MAX_CHUNKS = 6000
MAX_BYTES = 8 * 1024**2
TABLE_SECTIONS = FINANCIAL | {"financial_statements", "restated_financials"}
CONTINUED = re.compile(r"(.{1,155}?)\s*[(–-]\s*continued\s*\)?", re.I)
CONTENTS = re.compile(r"\.{3,}\s*\d+\s*$")
SCOPE_BOUNDARY = re.compile(
    r"(?:(?:standalone|consolidated)(?:\s+financial statements)?"
    r"|(?:as at|as on|(?:for the )?year ended)\s+\d.{5,36})", re.I
)
PERIOD_OR_BASIS = re.compile(r"\b(?:standalone|consolidated|as at|year ended)\b", re.I)
COLUMN_NUMBERS = re.compile(r"(?<!\S)\(?[-−]?\d[\d,.]*\)?\s{2,}\(?[-−]?\d[\d,.]*\)?\s*$")
NUMBER_LINE = re.compile(r"[\d,.()₹%−–\s-]+")
BREAKS = (re.compile(r"\n[ \t\r]*\n"), re.compile(r"[.!?]\s+"), re.compile(r"\s+"))


@dataclass(frozen=True)
class SplitterConfig:
    max_chars: int = 1200

    def __post_init__(self):
        if type(self.max_chars) is not int or not 256 <= self.max_chars <= 2000:
            raise ValueError("Chunk length must be between 256 and 2000 code points.")

    def identity(self):
        return {"method": METHOD, "text_representation": REPRESENTATION, "max_chars": self.max_chars,
                "overlap_chars": 0, "separator": JOIN, "domain": "D3", "claim_scope": "narrative_only"}


def split_span(text, start, end, ceiling):
    """Prefer paragraph and sentence ends, then whitespace, within the same exact span."""
    while start < end:
        while start < end and text[start].isspace():
            start += 1
        stop = min(end, start + ceiling)
        if stop < end:
            window = text[start:stop]
            for boundary in BREAKS:
                best = max((m.end() for m in boundary.finditer(window)), default=0)
                if best >= ceiling // 2:
                    stop = start + best
                    break
        trimmed = stop
        while trimmed > start and text[trimmed-1].isspace():
            trimmed -= 1
        if start < trimmed:
            yield start, trimmed
        start = stop


def is_contents(rows):
    return (any(row.text.casefold() in {"contents", "table of contents"} for row in rows[:12])
            or sum(bool(CONTENTS.search(row.text)) for row in rows) >= 2)


def resembles_grid(rows):
    """Withhold likely unlocated grids when native order cannot safely bound their rows."""
    return (sum(bool(COLUMN_NUMBERS.search(r.text)) or "|" in r.text or "\t" in r.text for r in rows) >= 2
            or sum(bool(NUMBER_LINE.fullmatch(r.text)) and len(r.text) > 1 for r in rows) >= 5)


def source_span(page, start, end):
    return dict(page=page["page_index"]+1, start=start, end=end, page_sha256=page["content_sha256"],
                status=page["status"], flags=json.loads(page["warnings"]))


def section_path(item, by_id):
    path = []
    while item is not None:
        path.append(dict(ordinal=item.ordinal, classification=item.classification, text=item.source.text,
                         page=item.page_number, start=item.source.start, end=item.source.end, page_sha256=item.page_digest))
        item = by_id.get(item.parent)
    return path[::-1]


def build_chunks(pages, items, config, check):
    """Read a repeatable page cursor. The original text is retained only in accepted chunks."""
    headings = defaultdict(list)
    by_id = {item.ordinal: item for item in items if item.kind == "section"}
    table_pages = {item.page_number for item in items if item.kind in {"table", "cell"} or item.classification in TABLE_SECTIONS}
    for item in by_id.values():
        headings[item.page_number].append(item)

    margins = Counter()
    for page in pages():
        if page["status"] == "native":
            physical = page["text"].strip().splitlines()
            if physical:
                margins.update({line.strip().casefold() for line in (physical[0], physical[-1]) if 3 <= len(line.strip()) <= 100})

    stats = dict(pages_considered=0, source_spans=0, excluded_pages={}, excluded_spans={},
                 excluded_codepoints={}, withheld_table_pages=[])
    result = []
    retained_bytes = 0
    active = None

    def exclude(reason, count):
        if count:
            stats["excluded_spans"][reason] = stats["excluded_spans"].get(reason, 0) + 1
            stats["excluded_codepoints"][reason] = stats["excluded_codepoints"].get(reason, 0) + count

    for page in pages():
        check()
        stats["pages_considered"] += 1
        number = page["page_index"] + 1
        text = page["text"]
        rows = list(lines(text))
        reason = None
        if page["status"] != "native":
            reason = page["status"]
        elif len(rows) > 2048 or any(len(row.text) > 2048 for row in rows):
            reason = "layout_limit"
        elif is_contents(rows):
            reason = "contents"
        elif number in table_pages or resembles_grid(rows):
            reason = "table_or_grid"
            stats["withheld_table_pages"].append(number)
        if reason:
            stats["excluded_pages"][reason] = stats["excluded_pages"].get(reason, 0) + 1
            exclude(reason, len(text))
            active = None
            continue

        previous = active
        active = None
        continued = False
        certified = {item.source.start: item for item in headings[number]}
        boundaries = []
        for index, row in enumerate(rows):
            continuation = CONTINUED.fullmatch(row.text) if index < 6 else None
            if (previous and continuation and heading(continuation[1]) == previous.classification
                    and previous.end_page >= number and not certified.get(row.start)):
                boundaries.append((row, previous, "continuation"))
                continue
            assigned = certified.get(row.start)
            if assigned:
                boundaries.append((row, assigned, "heading"))
            elif index in (0, len(rows)-1) and margins[row.text.casefold()] >= 3:
                boundaries.append((row, None, "repeated_margin"))
            elif heading(row.text) or SCOPE_BOUNDARY.fullmatch(row.text):
                boundaries.append((row, None, "unresolved_boundary"))

        cursor = 0
        page_start = len(result)

        def emit(end):
            nonlocal retained_bytes
            if active is None:
                if text[cursor:end].strip():
                    exclude("unclassified", end-cursor)
                return
            for start, stop in split_span(text, cursor, end, config.max_chars):
                check()
                fragment = text[start:stop]
                if len(fragment) < 24 or len(fragment.split()) < 4:
                    exclude("short_fragment", stop-start)
                    continue
                span = source_span(page, start, stop)
                prior = result[-1] if result else None
                if (continued and len(result) == page_start and prior and len(prior["spans"]) == 1
                        and prior["headings"][-1]["ordinal"] == active.ordinal
                        and prior["spans"][0]["page"] == number-1
                        and len(prior["text"]) + len(JOIN) + len(fragment) <= config.max_chars
                        and not PERIOD_OR_BASIS.search(prior["text"] + JOIN + fragment)):
                    prior["text"] += JOIN + fragment
                    prior["spans"].append(span)
                    retained_bytes += len(JOIN)
                else:
                    result.append(dict(text=fragment, spans=[span], headings=section_path(active, by_id)))
                retained_bytes += len(fragment.encode())
                stats["source_spans"] += 1
                if len(result) > MAX_CHUNKS or retained_bytes > MAX_BYTES:
                    raise ValueError("chunk_capacity")

        for row, item, boundary in boundaries:
            emit(row.start)
            if boundary == "continuation":
                active = item
                continued = True
            elif boundary != "repeated_margin":
                active = item
                continued = False
            exclude(boundary, row.end-row.start)
            cursor = row.end
        emit(len(text))

    stats["chunks"] = len(result)
    stats["text_bytes"] = retained_bytes
    return result, stats
