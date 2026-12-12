"""Conservative deterministic reconstruction over immutable native text. No PDF or network I/O."""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
import re

from .structure_contracts import AmountPreview, LocatedAmount, StructureItem, TextSpan


METHOD = "document-structure-3"
MAX_ITEMS = 6000
MAX_PAGE_ITEMS = 80
FINANCIAL = {"balance_sheet", "profit_loss", "cash_flow"}
FAMILIES = {
    "financial_statements": r"(?:standalone|consolidated) financial statements",
    "balance_sheet": r"(?:(?:standalone|consolidated|restated) )?(?:balance sheet|statement of assets and liabilities)",
    "profit_loss": r"(?:(?:standalone|consolidated|restated) )?statement of profit (?:and|&) loss",
    "cash_flow": r"(?:(?:standalone|consolidated|restated) )?(?:cash flow statement|statement of cash flows)",
    "accounting_policies": r"(?:material |significant |summary of significant )?accounting policies",
    "notes": r"notes to (?:the )?(?:(?:standalone|consolidated) )?financial statements",
    "receivables": r"trade receivables(?: age?ing(?: schedule)?)?",
    "related_party": r"related party (?:transactions|disclosures)",
    "contingencies": r"contingent liabilities(?: and commitments)?",
    "borrowings": r"(?:(?:short|long)[ -]term )?borrowings",
    "audit_report": r"independent auditors?['’]?s? report",
    "audit_opinion": r"(?:audit |qualified |adverse |unmodified )?opinion|disclaimer of opinion",
    "basis_for_opinion": r"basis for (?:qualified |adverse |disclaimer of )?opinion",
    "key_audit_matters": r"key audit matters?",
    "going_concern": r"(?:material uncertainty related to )?going concern",
    "emphasis": r"emphasis of matters?",
    "other_matter": r"other matters?",
    "caro": r"companies \(auditor['’]s report\) order,? 20[0-9]{2}|caro 20[0-9]{2}",
    "governance": r"(?:report on )?corporate governance",
    "ownership": r"(?:promoter(?:s)? and shareholding disclosures|shareholding pattern|our promoters and promoter group)",
    "risk_factors": r"risk factors", "offer_structure": r"(?:offer|issue) structure|structure of the offer",
    "objects": r"objects of the (?:issue|offer)|use of proceeds",
    "restated_financials": r"restated financial (?:information|statements)",
}
DATE_SUFFIX = r"(?:\s+(?:as (?:at|on)|for the year ended)\s+[a-z0-9, ./-]{6,35})?"
HEADINGS = re.compile("|".join(f"(?P<{kind}>{pattern})" for kind, pattern in FAMILIES.items()), re.I)
PREFIX = re.compile(r"^(?:(?:annexure|section|note)\s+[\divxA-Z.-]{1,8}\s*[:.–-]\s*|\d{1,2}[.)]\s+)", re.I)
NUMBER = re.compile(r"(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3}|[0-9]+)(?:\.[0-9]+)?)")
UNIT = re.compile(r"\(?(?:(?:amounts? )?in )?(INR|Rs\.?|₹)\s+(?:in )?(lakhs?|lacs?|crores?|millions?|thousands?)\)?", re.I)
BASIS = re.compile(r"(standalone|consolidated)", re.I)
SECTION_BASIS = re.compile(BASIS.pattern + r" financial statements", re.I)
INLINE_UNIT = re.compile(r"\s+(\([^()]{2,48}\))$")
NOTE_HEADER = re.compile(r"notes?(?: (?:no\.?|number))?", re.I)
NOTE_REF = re.compile(r"\d{1,3}(?:\.\d{1,3})?[a-z]?", re.I)
MISSING_VALUES = {"", "-", "—", "–"}
PERIOD = re.compile(r"(as at|as on|(?:for the )?year ended) (\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)? (?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?),? \d{4})", re.I)
AUDIT_CHILDREN = {"audit_opinion", "basis_for_opinion", "key_audit_matters", "going_concern", "emphasis", "other_matter", "caro"}
NOTE_CHILDREN = {"receivables", "related_party", "contingencies", "borrowings"}


def numeric(raw):
    """Decimal string at reported precision. Blanks, note markers, mixed signs and percentages abstain."""
    if not 1 <= len(raw) <= 40:
        return None
    body = raw
    if raw.startswith("(") and raw.endswith(")"):
        body = raw[1:-1]
    elif raw.startswith(("-", "−")):
        body = raw[1:]
    if not NUMBER.fullmatch(body):
        return None
    value = Decimal(body.replace(",", ""))
    return format(value.copy_negate() if body != raw else value, "f")


def lines(text):
    offset = 0
    for raw in text.splitlines(keepends=True):
        value = raw.strip()
        if value:
            start = offset + len(raw) - len(raw.lstrip())
            yield TextSpan(start=start, end=start + len(value), text=value)
        offset += len(raw)


def inline_unit(line):
    item = INLINE_UNIT.search(line)
    return item if item and UNIT.fullmatch(item[1]) else None


def heading(line):
    if len(line) > 155:
        return None
    value = PREFIX.sub("", " ".join(line.split()), count=1)
    unit = inline_unit(value)
    if unit:
        value = value[:unit.start()]
    match = HEADINGS.match(value)
    if match and (match.end() == len(value) or
                  match.lastgroup in FINANCIAL and re.fullmatch(DATE_SUFFIX, value[match.end():], re.I)):
        return match.lastgroup
    return None


def columns(line, delimiter):
    offset = 0
    for boundary in list(delimiter.finditer(line.text)) + [None]:
        end = boundary.start() if boundary else len(line.text)
        part = line.text[offset:end]
        start = line.start + offset + len(part) - len(part.lstrip())
        yield TextSpan(text=part.strip(), start=start, end=start + len(part.strip()))
        if boundary:
            offset = boundary.end()


def period_end(token):
    if "-" in token:
        return date.fromisoformat(token)
    token = re.sub(r"^(\d{1,2})(?:st|nd|rd|th)(?= )", r"\1", token, flags=re.I).replace(",", "")
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(token, fmt).date()
        except ValueError:
            continue
    raise ValueError("unrecognized fiscal date")


def table_context(rows, anchor, scope):
    if anchor > 1 or not 4 <= len(rows) <= MAX_PAGE_ITEMS:
        return None
    title = rows[anchor]
    # The current amount contract exposes entity basis. Restated table
    # candidates remain visible until their presentation has an explicit contract.
    if re.match(r"restated\b", PREFIX.sub("", title.text, count=1), re.I):
        return None
    # Only an immediately adjacent, explicit financial-statements heading can
    # extend into a statement. Narrative and other sections supply no basis.
    section = SECTION_BASIS.fullmatch(rows[0].text) if anchor else None
    if anchor and not section:
        return None
    source_spans = [(rows[0], section)] if section else []
    table_basis = BASIS.match(title.text)
    if table_basis:
        source_spans.append((title, table_basis))
    next_row = anchor + 1
    explicit_basis = BASIS.fullmatch(rows[next_row].text)
    if explicit_basis:
        source_spans.append((rows[next_row], explicit_basis))
        next_row += 1
    if len({match[1].casefold() for _, match in source_spans}) != 1:
        return None
    line, match = source_spans[-1]
    basis = TextSpan(start=line.start, end=line.start + len(match[0]), text=match[0])
    if scope["reporting_basis"] not in (None, "Both", match[1].title()):
        return None
    printed_unit = inline_unit(title.text)
    if printed_unit:
        units = TextSpan(start=title.start + printed_unit.start(1), end=title.start + printed_unit.end(1), text=printed_unit[1])
    else:
        units = rows[next_row]
        next_row += 1
    unit = UNIT.fullmatch(units.text)
    if not unit or scope["currency"] not in (None, "INR") or next_row >= len(rows):
        return None
    if unit[1].casefold().startswith("rs") and scope["currency"] != "INR":
        return None
    return basis, units, unit[2].lower(), next_row


def grid(rows, kind, anchor, scope):
    """Propose associations only where the source advertises scope and visible delimiters."""
    context = table_context(rows, anchor, scope)
    if not context:
        return []
    basis, units, scale, header_index = context
    header = rows[header_index]
    # Repeated spaces in proportional-font native output cannot prove column alignment.
    # Restrict whitespace-only layouts to a single date and a single complete value per row.
    whitespace = "|" not in header.text and "\t" not in header.text
    delimiter = re.compile(r" {2,}" if whitespace else r"\|" if "|" in header.text else r"\t")
    headers = list(columns(header, delimiter))
    if whitespace and len(headers) != 2:
        return []
    if not 2 <= len(headers) <= 6 or headers[0].text.lower() != "particulars":
        return []
    first_period = 2 if not whitespace and NOTE_HEADER.fullmatch(headers[1].text) else 1
    if not 1 <= len(headers) - first_period <= 4:
        return []
    periods = [PERIOD.fullmatch(col.text) for col in headers[first_period:]]
    clock = "as at" if kind == "balance_sheet" else "year ended"
    if not all(m and (m[1].lower() in {"as at", "as on"}) == (clock == "as at") for m in periods):
        return []
    try:
        dates = [period_end(m[2]) for m in periods]
    except ValueError:
        return []
    if len(set(dates)) != len(dates):
        return []
    rows_out = []
    cell_limit = MAX_PAGE_ITEMS - (3 if anchor else 2)
    labels = set()
    for line in rows[header_index + 1:]:
        if not delimiter.search(line.text) or len(line.text) > 512:
            return []  # Continuations, notes, extra contexts and merged headers require visual reconstruction.
        parts = list(columns(line, delimiter))
        label = parts[0]
        if (len(parts) != len(headers) or not re.fullmatch(r"[A-Za-z][A-Za-z &()/,-]{1,94}", label.text)
                or label.text.casefold() in labels):
            return []
        labels.add(label.text.casefold())
        if first_period == 2 and parts[1].text not in MISSING_VALUES and not NOTE_REF.fullmatch(parts[1].text):
            return []
        for index, token in enumerate(parts[first_period:]):
            if token.text in MISSING_VALUES:
                continue
            value = numeric(token.text)
            if value is None or len(rows_out) >= cell_limit:
                return []
            rows_out.append((token, dict(row=label, column=headers[index + first_period], basis=basis, units=units,
                period_end=dates[index].isoformat(), period_kind=clock, currency="INR", scale=scale, decimal_value=value)))
    return rows_out


def unassociated_previews(rows):
    """Offer bounded page-token navigation without inventing row or period identity."""
    found = []
    for row in rows:
        for match in re.finditer(r"(?<!\S)[(−-]?[0-9][0-9,.]{1,33}\)?(?!\S)", row.text):
            raw = match[0]
            if ("," in raw or "." in raw) and numeric(raw) is not None:
                start = row.start + match.start()
                found.append(AmountPreview(token=TextSpan(text=raw, start=start, end=start + len(raw))))
                if len(found) == 4:
                    return found
    return found


def section_level(kind):
    if kind in NOTE_CHILDREN | AUDIT_CHILDREN:
        return 2
    if kind in FINANCIAL or kind in {"notes", "accounting_policies"}:
        return 1
    return 0


def classify(pages, scope):
    """pages() is a repeatable cursor over the same read snapshot. Never retain a document's full text."""
    edges = Counter()
    for page in pages():
        # Repeated margin headings on three or more pages are navigation candidates, not new sections.
        content = page["text"].strip().splitlines()
        if content:
            edges.update({line.strip().casefold() for line in [content[0], content[-1]] if heading(line)})
    items, warnings, stack = [], set(), []
    for page in pages():
        number = page["page_index"] + 1
        if page["status"] != "native":
            stack.clear()
            warnings.add("Coverage gaps interrupt inferred section ranges.")
            continue
        native = page["text"]
        physical_lines = native.splitlines()
        if len(physical_lines) > 2048 or any(len(line) > 2048 for line in physical_lines):
            stack.clear()
            warnings.add("A page exceeded the bounded line layout. Inspect its native text.")
            continue
        rows = list(lines(native))
        if any(row.text.lower() in {"contents", "table of contents"} for row in rows[:12]) or sum(
                bool(re.search(r"\.{3,}\s*\d+\s*$", row.text)) for row in rows) >= 2:
            stack.clear()
            continue
        # Carry a physical range onto another page only with an explicit continuation of that section.
        continuation = None
        for row in rows[:6]:
            marker = re.fullmatch(r"(.{1,155}?)\s*[(–-]\s*continued\s*\)?", row.text, re.I)
            if marker:
                continuation = heading(marker[1])
                break
        if not any(section.classification == continuation for section in stack):
            stack.clear()
        else:
            while stack[-1].classification != continuation:
                stack.pop()
        matched = [(i, kind) for i, row in enumerate(rows) if (kind := heading(row.text))
                   and not (i and re.search(r"\b(?:see|refer to|forming part of|as described in|set out in)\b.{0,110}\b(?:the|section|in|of|to)$",
                                            rows[i-1].text[-160:], re.I))
                   and not (i in (0, len(rows)-1) and edges[row.text.casefold()] >= 3)]
        table_signal = any(re.search(r"\d[\d,]*\.\d+|\b\d{1,3},\d{3}\b", row.text)
                           or "|" in row.text or "\t" in row.text for row in rows)
        start_count = len(items)

        def add(kind, category, span, assessment, **kwargs):
            item = StructureItem(ordinal=len(items)+1, kind=kind, classification=category, page_number=number,
                end_page=number, pdf_label=page["pdf_label"], page_digest=page["content_sha256"],
                page_status=page["status"], source=span, assessment=assessment, **kwargs)
            items.append(item)
            return item

        for i, category in matched:
            level = section_level(category)
            while stack and section_level(stack[-1].classification) >= level:
                stack.pop()
            parent = stack[-1] if stack else None
            allowed = ({"audit_report"} if category in AUDIT_CHILDREN else {"notes"} if category in NOTE_CHILDREN
                       else {"financial_statements", "restated_financials"})
            if category in AUDIT_CHILDREN and not (parent and parent.classification == "audit_report"):
                continue  # A bare term is also common outside independent auditor reports.
            if category in NOTE_CHILDREN and not (parent and parent.classification == "notes") and not PREFIX.match(rows[i].text):
                continue  # A bare account label is also a common table row.
            parent_id = parent.ordinal if parent and parent.classification in allowed else None
            item = add("section", category, rows[i], "candidate", parent=parent_id)
            stack.append(item)
            if category in FINANCIAL | NOTE_CHILDREN and table_signal and len(items) - start_count < MAX_PAGE_ITEMS:
                cells = grid(rows, category, i, scope) if category in FINANCIAL else []
                table = add("table", category, rows[i], "supported" if cells else "ambiguous", parent=item.ordinal,
                    raw_previews=[] if cells else unassociated_previews(rows),
                    limitation=None if cells else "Column order, period, scope or units require original-page review.")
                for token, association in cells:
                    add("cell", category, token, "supported", parent=table.ordinal,
                        amount=LocatedAmount(table_id=table.ordinal, **association))
            if len(items) - start_count >= MAX_PAGE_ITEMS:
                break
        if not matched and any(re.fullmatch(r"particulars(?:\s+.*)?", r.text, re.I) for r in rows):
            candidates = [r for r in rows if len(r.text) <= 150 and r.text.lower().startswith("particulars")]
            if candidates and sum(bool(re.search(r"\d[\d,]*\.\d{2}\b", r.text)) for r in rows) >= 2:
                add("table", "unclassified", candidates[0], "ambiguous", raw_previews=unassociated_previews(rows), limitation="Unresolved table identity and columns.")
        if len(items) - start_count >= MAX_PAGE_ITEMS:
            warnings.add("Per-page candidate limit reached. Inspect the native page.")
        for section in stack:
            section.end_page = number
        if len(items) > MAX_ITEMS:
            raise ValueError("structure_capacity")
    return items, sorted(warnings)
