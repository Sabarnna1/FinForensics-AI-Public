"""Deterministic workbook layout discovery and reviewed financial mapping."""
from collections import defaultdict
from dataclasses import dataclass, field as dataclass_field
from pathlib import Path
from typing import Literal
import re

from openpyxl.utils import get_column_letter
from pydantic import BaseModel, ConfigDict, Field

from .imports import MAX_ROWS, MISSING, excel_file, financial_period, mapped_source, sheet_frame, workbook_cell_issues
from .models import FIELDS, UNITS, WORKBOOK_VINTAGE_WARNING, CompanyCase, number, same_amount
from . import moneycontrol as mc


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


ALIASES = {
    "revenue": ("revenue from operations net", "net operating revenue", "nor", "net sales", "sales", "revenue from operations"),
    "profit": ("profit loss for the period", "profit for the period", "profit loss for the year", "profit for the year",
               "reported profit after tax", "profit after tax", "net profit", "pat"),
    "continuing_profit": ("profit loss from continuing operations", "profit from continuing operations", "profit from continuing operations after tax"),
    "operating_cash_flow": ("net cashflow from operating activities", "net cash flow from operating activities",
                            "cash from operating activity", "net cash from operating activities", "net cash generated from operating activities",
                            "operating cash flow", "cash from operations", "cfo"),
    "receivables": ("net trade receivables", "trade receivables", "accounts receivable net", "receivables", "debtors"),
    "inventory": ("inventories", "inventory"),
    "cost_of_sales": ("cost of sales including d a", "cost of goods sold including depreciation", "cost of sales including depreciation"),
    "total_expenses": ("total expenses", "total expenditure including interest and depreciation"),
    "finance_cost": ("finance costs", "finance cost", "interest expense"),
    "sga": ("selling general and administrative expenses", "selling and admin", "selling and administrative expenses",
            "sg a", "sga"),
    "depreciation": ("depreciation and amortisation expenses", "depreciation and amortization", "depreciation and amortisation",
                     "depreciation", "depreciation and amortization expenses"),
    "total_assets": ("total assets",),
    "current_assets": ("total current assets", "current assets"),
    "ppe": ("net tangible assets ppe", "tangible assets", "property plant and equipment net", "property plant and equipment", "net ppe"),
    "intangibles": ("intangible assets",),
    "cwip": ("capital work in progress", "cwip"),
    "noncurrent_investments": ("non current investments", "long term investments"),
    "current_liabilities": ("total current liabilities", "current liabilities"),
    "long_term_debt": ("long term borrowings", "non current borrowings", "long term debt"),
    "short_term_debt": ("short term borrowings", "current borrowings", "short term debt"),
    "debt": ("total interest bearing debt", "total borrowings", "borrowings", "total debt"),
    "equity": ("total equity including non controlling interest", "total equity"),
    "reported_pbt": ("profit loss before tax", "profit before tax", "reported profit before tax", "pbt"),
    "tax_expense": ("total tax expenses", "tax expense", "total tax expense"),
    "trade_payables": ("trade payables", "accounts payable"),
    # Bare "Total liabilities" is ambiguous, so mapping it requires review.
    "total_liabilities_equity": ("total capital and liabilities", "total liabilities and equity", "total equity and liabilities"),
    "noncurrent_assets": ("total non current assets", "non current assets"),
    "opening_cash": ("cash and cash equivalents begin of year", "cash and cash equivalents at beginning of year", "opening cash"),
    "closing_cash": ("cash and cash equivalents end of year", "cash and cash equivalents at end of year", "closing cash"),
    "cash_change": ("net inc dec in cash and cash equivalents", "net change in cash and cash equivalents"),
    "noncurrent_liabilities": ("total non current liabilities",),
    "retained_earnings": ("retained earnings", "accumulated retained earnings", "accumulated deficit"),
    "reported_ebit": ("ebit", "earnings before interest and tax"),
}
FIELD_GROUP = {field: "Profit and loss" for field in (
    "revenue", "profit", "continuing_profit", "cost_of_sales", "total_expenses", "finance_cost",
    "sga", "depreciation", "reported_pbt", "tax_expense", "reported_ebit")}
FIELD_GROUP.update({field: "Cash flow" for field in ("operating_cash_flow", "opening_cash", "closing_cash", "cash_change")})
FIELD_GROUP.update({field: "Balance sheet" for field in FIELDS.keys() - FIELD_GROUP.keys()})
PERIOD_LABELS = {"indicator", "particulars", "fiscal year", "fy", "financial year", "year",
                 "period", "period end", "report date", "date", "year ended"}
IGNORE = re.compile(r"\b(growth|quarterly|quarters|valuation|peers|ratios|per share|percentage)\b", re.I)
UNITS_PATTERN = re.compile(r"\b(crores?|cr|lakhs?|lacs?|millions?|billions?|thousands?|units)\b", re.I)


def section_type(value):
    key = norm(value)
    if key in ("p l", "profit and loss", "profit loss", "income statement", "statement of profit and loss"):
        return "Profit and loss"
    if key in ("balance sheet", "statement of financial position"):
        return "Balance sheet"
    if key in ("cash flow", "cash flows", "cash flow statement", "statement of cash flows"):
        return "Cash flow"


def units_in(text):
    hits = set()
    for match in UNITS_PATTERN.finditer(str(text)):
        value = match[1].lower().rstrip("s")
        value = "crore" if value == "cr" else "lakh" if value == "lac" else value
        hits.add(value + "s")
    return hits


def currencies_in(text):
    hits = set()
    for pattern, value in ((r"₹|\b(?:INR|rupees?|Rs\.?)\b", "INR"), (r"\bUSD\b|US\$", "USD"),
                           (r"€|\bEUR\b", "EUR"), (r"£|\bGBP\b", "GBP"), (r"\b(?:JPY|CAD|AUD|SGD|AED|CHF|CNY)\b", None)):
        for match in re.finditer(pattern, str(text), re.I):
            hits.add(value or match[0].upper())
    return hits


def bases_in(text):
    return {basis for basis, pattern in (
        ("Standalone", r"\b(?:standalone|stand alone|unconsolidated|separate financial statements)\b"),
        ("Consolidated", r"\b(?:consolidated|group accounts)\b"),
    ) if re.search(pattern, text, re.I)}


def basis_of(text):
    hits = bases_in(text)
    return next(iter(hits)) if len(hits) == 1 else None


def annual(value):
    # Most cells in an annual sheet are amounts. Avoid date parsing for non-year numbers.
    if isinstance(value, (int, float)) and not (1900 <= value <= 2199 and value % 1 == 0):
        return None
    clean = value
    if isinstance(value, str):
        clean = re.sub(r"\s*[\[(]([^\])]+)[\])]", lambda match: (
            "" if units_in(match[1]) or currencies_in(match[1]) or bases_in(match[1]) else match[0]), value)
    try:
        year, month, restated, end_date, start_date = financial_period(clean)
        if 1900 <= year <= 2199:
            units, currencies, bases = ((units_in(value), currencies_in(value), bases_in(value)) if isinstance(value, str)
                                        else (set(), set(), set()))
            return {"year": year, "month": month, "restated": restated, "label": str(value),
                    "comparative": bool(re.search(r"\bcomparative\b", str(value), re.I)),
                    "fiscal_start": start_date, "fiscal_end": end_date, "unit": next(iter(units)) if len(units) == 1 else None,
                    "currency": next(iter(currencies)) if len(currencies) == 1 else None,
                    "basis": next(iter(bases)) if len(bases) == 1 else None,
                    "scope_conflict": any(len(items) > 1 for items in (units, currencies, bases))}
    except ValueError:
        return None


def clean_label(value):
    return norm(re.sub(r"\s*[\[(][^\])]*(?:crore|lakh|million|billion|thousand|INR|USD|EUR|GBP|₹)[^\])]*[\])]", "", str(value), flags=re.I))


def raw_number(value):
    try:
        return None if value is None or str(value).strip().lower() in MISSING else number(value)
    except ValueError:
        return None


def mapping_options(lines, populated):
    options, ambiguous = {}, {}
    keys = {position: clean_label(name) for position, name in lines.items()}
    for field, aliases in ALIASES.items():
        positions = [position for position, key in keys.items() if key in aliases]
        if len(positions) > 1:
            positions = [position for position in positions if populated(position)] or positions
        if len(positions) == 1:
            options[field] = positions[0]
        elif positions:
            ambiguous[field] = positions
    return options, ambiguous


@dataclass
class Block:
    report: dict
    rows: list
    cell_issues: dict = dataclass_field(default_factory=dict)

    def raw(self, period, position):
        row, col = (position, period) if self.report["orientation"] == "years_in_columns" else (period, position)
        data = self.rows[row] if row < len(self.rows) else ()
        return data[col] if col < len(data) else None, f"{get_column_letter(col + 1)}{row + 1}"


def metadata_lines(rows, stop):
    preceding = rows[max(0, stop - 8):stop]
    boundary = max((i for i, row in enumerate(preceding) if row and section_type(row[0])), default=0)
    headers = [" ".join(str(value) for value in row if isinstance(value, str)) for row in preceding[boundary:]
               if sum(bool(value) for value in row) <= 3]
    for position, token in enumerate(rows[stop]):
        if isinstance(token, str) and not annual(token) and (position == 0 or norm(token).startswith(("amount in", "figures in"))):
            headers.append(token)
    return headers


def scoped_lines(lines, rows, header, anchor, orientation):
    if orientation != "years_in_columns":
        return {}
    current, result = {}, {}
    for position in range(header + 1, max(lines, default=header) + 1):
        if position not in lines:
            continue
        name = lines[position]
        key = norm(name)
        has_values = any(value not in (None, "") for i, value in enumerate(rows[position]) if i != anchor)
        if not has_values and key.startswith(("figures", "amounts", "currency", "units", "reporting", "presented")):
            for field, plural, items in (("unit", "units", units_in(name)), ("currency", "currencies", currencies_in(name)),
                                         ("basis", "bases", bases_in(name))):
                if items:
                    current[f"mixed_{plural}"] = len(items) > 1
                    current[field] = next(iter(items)) if len(items) == 1 else None
        if not has_values and (key in ("standalone", "consolidated") or key.startswith(("standalone results", "consolidated results"))):
            current["basis"] = basis_of(name)
            current["mixed_bases"] = len(bases_in(name)) > 1
        result[position] = current.copy()
    return result


def identify_company(filename, rows):
    for row in rows[:20]:
        for index, value in enumerate(row[:5]):
            if norm(value) in ("company name", "company", "name of company") and index + 1 < len(row) and row[index + 1]:
                return str(row[index + 1]).strip()
            match = re.match(r"^\s*(?:company name|company)\s*:\s*(.+)", str(value), re.I)
            if match:
                return match[1]
    slug = re.sub(r"[-_ ]?(?:profit[-_ ]loss|balance[-_ ]sheet|cash[-_ ]flow)(?:\s*\(\d+\))?$", "", Path(filename).stem, flags=re.I)
    return slug.replace("-", " ").replace("_", " ").title() if slug != Path(filename).stem else None


def detect_sheet(rows, sheet, filename, key, cell_issues=None):
    if not rows or IGNORE.search(sheet):
        return []
    moneycontrol = any(row and norm(row[0]) == "indicator" for row in rows[:20]) and basis_of(sheet) is not None
    group_heading = section_type(sheet) or section_type(Path(filename).stem.replace("-", " "))
    candidates = []
    for i, row in enumerate(rows):
        populated = [(j, value) for j, value in enumerate(row) if value not in (None, "")]
        if not populated:
            continue
        first = norm(populated[0][1])
        possible_kind = section_type(populated[0][1])
        if possible_kind and len(populated) == 1:
            group_heading = possible_kind
        if IGNORE.search(str(populated[0][1])) and (len(populated) == 1 or "quarter" in first):
            group_heading = "Ignore"
        if group_heading == "Ignore":
            continue
        periods = [dict(found, position=j) for j, value in populated if (found := annual(value))]
        first_col = populated[0][0]
        first_known = first in PERIOD_LABELS
        finance_first = any(first in aliases for aliases in ALIASES.values())
        if periods and not finance_first and (first_known or len(periods) >= 2 and
                (any(p["month"] for p in periods) or first_col > 0 and len(periods) >= len(populated) - 1)):
            orientation = "years_in_columns"
            anchor = first_col if first_known else max(0, periods[0]["position"] - 1)
        else:
            date_position = next((j for j, value in populated if isinstance(value, str) and
                                  norm(value) in PERIOD_LABELS - {"indicator", "particulars"}), None)
            if date_position is None or len(populated) < 2:
                continue
            orientation, anchor, periods = "years_in_rows", date_position, []
        description = [sheet, *metadata_lines(rows, i)]
        basis = basis_of(sheet) or next((value for text in reversed(description) if (value := basis_of(text))), None)
        candidates.append((i, orientation, anchor, periods, group_heading, basis, description))

    blocks = []
    for index, (header, orientation, anchor, periods, suggested, basis, description) in enumerate(candidates):
        limit = candidates[index + 1][0] if index + 1 < len(candidates) else len(rows)
        if orientation == "years_in_columns":
            lines = {i: str(rows[i][anchor]).strip() for i in range(header + 1, limit) if anchor < len(rows[i]) and
                     isinstance(rows[i][anchor], str) and rows[i][anchor].strip()}
        else:
            lines = {i: str(value).strip() for i, value in enumerate(rows[header]) if i != anchor and str(value).strip()}
            for i in range(header + 1, limit):
                if anchor < len(rows[i]) and (found := annual(rows[i][anchor])):
                    periods.append(dict(found, position=i))
        if not lines or not periods:
            continue
        for period in periods:
            row, col = (header, period["position"]) if orientation == "years_in_columns" else (period["position"], anchor)
            period["cell"] = f"{get_column_letter(col + 1)}{row + 1}"
        def populated(position):
            for period in periods:
                r, c = (position, period["position"]) if orientation == "years_in_columns" else (period["position"], position)
                if c < len(rows[r]) and raw_number(rows[r][c]) is not None:
                    return True
            return False

        mapping, ambiguous = mapping_options(lines, populated)
        if not (mapping or ambiguous) and not (suggested or norm(rows[header][anchor]) in PERIOD_LABELS):
            continue
        groups = {FIELD_GROUP[field] for field in mapping.keys() | ambiguous.keys()}
        kind = suggested if suggested and len(groups) < 2 else next(iter(groups)) if len(groups) == 1 else "Combined"
        profile = None
        if moneycontrol and orientation == "years_in_columns":
            profile = mc.profile(lines, populated, clean_label)
        if profile:
            kind, mapping, ambiguous = profile
        elif kind != "Combined" and groups - {kind}:
            mapping = {field: line for field, line in mapping.items() if FIELD_GROUP[field] == kind}
            ambiguous = {field: lines for field, lines in ambiguous.items() if FIELD_GROUP[field] == kind}
        repeated = {p["year"] for p in periods if sum(q["year"] == p["year"] for q in periods) > 1}
        notes = []
        if not mapping:
            notes.append("Annual periods were detected without confident financial aliases. Choose the original line labels to map.")
        if repeated:
            notes.append("Select one column or row per repeated fiscal year, checking annual, original and restated labels.")
        if ambiguous:
            notes.append("Review competing source lines for " + ", ".join(FIELDS[field] for field in ambiguous) + ".")
        if any(p["scope_conflict"] for p in periods):
            notes.append("Exclude periods with conflicting reporting basis, unit or currency labels in their headers.")
        if cell_issues and any(issue == "missing_formula_cache" for _, issue in cell_issues.values()):
            notes.append("Some Excel formulas have no cached value. Selected cells remain unavailable.")
        declared_units = set().union(*(units_in(text) for text in description))
        declared_currencies = set().union(*(currencies_in(text) for text in description))
        declared_bases = set().union(*(bases_in(text) for text in description))
        mixed_metadata = len(declared_units) > 1 or len(declared_currencies) > 1
        unit = next(iter(declared_units)) if len(declared_units) == 1 else None
        currency = next(iter(declared_currencies)) if len(declared_currencies) == 1 else None
        period_units = {period["unit"] for period in periods}
        period_currencies = {period["currency"] for period in periods}
        if len(period_units) == 1 and None not in period_units:
            unit = unit or next(iter(period_units))
        if len(period_currencies) == 1 and None not in period_currencies:
            currency = currency or next(iter(period_currencies))
        if mixed_metadata:
            notes.append("Conflicting statement-level unit or currency labels. Exclude this block unless selected periods declare their own units and currency.")
        if len(declared_bases) > 1:
            notes.append("Source mentions both reporting bases. Select periods with an explicit reporting basis.")
            for period in periods:
                period["scope_conflict"] |= period["basis"] is None
        if moneycontrol and (not unit or not currency):
            notes.append("Moneycontrol-style export. Confirm any currency or unit the worksheet does not declare.")
        scopes = scoped_lines(lines, rows, header, anchor, orientation)
        blocks.append(Block({"id": f"{key}:{header}:{orientation}", "file": filename, "sheet": sheet, "header": header + 1,
                             "orientation": orientation, "kind": kind, "adapter": "moneycontrol" if profile else "generic",
                             "basis": basis, "unit": unit,
                             "currency": currency, "mixed_units": len(declared_units) > 1,
                             "mixed_currencies": len(declared_currencies) > 1, "suggested_unit": "crores" if moneycontrol else None,
                             "suggested_currency": "INR" if moneycontrol else None, "company": identify_company(filename, rows),
                             "periods": periods, "mapping": mapping, "ambiguous_fields": ambiguous, "lines": lines,
                             "line_metadata": scopes, "warnings": notes}, rows, cell_issues or {}))
    return blocks


def scan_workbooks(files):
    blocks = []
    for index, (data, name) in enumerate(files):
        with excel_file(data, name) as book:
            issues = workbook_cell_issues(data, name, {sheet for sheet in book.sheet_names if not IGNORE.search(sheet)})
            for sheet_index, sheet in enumerate(book.sheet_names):
                if IGNORE.search(sheet):
                    continue
                frame = sheet_frame(book, sheet)
                if len(frame) > MAX_ROWS:
                    raise ValueError(f"{name} / {sheet} exceeds the worksheet row limit")
                rows = list(frame.itertuples(index=False, name=None))
                blocks.extend(detect_sheet(rows, sheet, name, f"{index}:{sheet_index}", issues.get(sheet)))
    return blocks


def preview_direct(files):
    return [block.report for block in scan_workbooks(files)]


class BlockSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    basis: str
    currency: str
    unit: str
    periods: list[int] = Field(min_length=1)
    mapping: dict[str, int]


class DirectMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company: str
    symbol: str
    universe: str
    sector: str = "Unknown"
    company_type: Literal["unclassified", "public_manufacturing", "nonfinancial_nonmanufacturing", "financial"] = "unclassified"
    altman_variant: Literal["fal", "original", "nonmanufacturing"] | None = None
    blocks: list[BlockSelection] = Field(min_length=1)


def direct_case(files, configuration):
    config = DirectMapping.model_validate_json(configuration)
    return mapped_case(scan_workbooks(files), config)


def mapped_case(detected, config):
    blocks = {block.report["id"]: block for block in detected}
    years = {}
    seen = set()
    companies = set()
    for selection in config.blocks:
        if selection.id not in blocks or selection.id in seen:
            raise ValueError("Select each detected worksheet block at most once")
        seen.add(selection.id)
        block = blocks[selection.id]
        report = block.report
        if report["company"]:
            company = re.sub(r"\b(?:limited|ltd|inc|plc)\b", "", norm(report["company"])).strip()
            companies.add(company)
            if len(companies) > 1:
                raise ValueError("The selected blocks identify different companies. Import each company separately.")
        if selection.basis not in {"Standalone", "Consolidated"} or not re.fullmatch(r"[A-Z]{3}", selection.currency) or selection.unit not in UNITS:
            raise ValueError("Confirm reporting basis, currency and units for each selected block")
        if any(report[field] and report[field] != getattr(selection, field) for field in ("basis", "unit", "currency")):
            raise ValueError(f"Mapping conflicts with declared metadata in {report['file']} / {report['sheet']}")
        if not selection.mapping or any(field not in FIELDS or line not in report["lines"] for field, line in selection.mapping.items()):
            raise ValueError("Map valid financial fields to source lines")
        if len(selection.mapping) != len(set(selection.mapping.values())):
            raise ValueError("Map each source line to at most one financial field")
        available = {period["position"]: period for period in report["periods"]}
        if any(pos not in available for pos in selection.periods):
            raise ValueError("Invalid source period")
        selected = [available[pos] for pos in selection.periods]
        if len({period["year"] for period in selected}) != len(selected):
            raise ValueError(f"Duplicate fiscal years in {report['file']} / {report['sheet']}. Select one period per year.")
        lines = report["lines"] if report["adapter"] == "moneycontrol" else {
            position: report["lines"][position] for position in selection.mapping.values()}
        line_scope = {}
        for position, name in lines.items():
            scope = report["line_metadata"].get(position, {})
            units, currencies, bases = units_in(name), currencies_in(name), bases_in(name)
            conflict = (any(len(items) > 1 for items in (units, currencies, bases)) or
                        any(scope.get(prop) for prop in ("mixed_units", "mixed_currencies", "mixed_bases")))
            line_scope[position] = (next(iter(units), None) or scope.get("unit"),
                                    next(iter(currencies), None) or scope.get("currency"),
                                    next(iter(bases), None) or scope.get("basis"), conflict)
        digit_labels = {position: clean_label(name) for position, name in lines.items()} if report["adapter"] == "moneycontrol" else {}
        for period in selected:
            year = period["year"]
            if (period["scope_conflict"] or (report["mixed_units"] and not period["unit"])
                    or (report["mixed_currencies"] and not period["currency"])):
                raise ValueError("Resolve conflicting statement units and currencies or reporting basis before importing")
            period_basis = period["basis"] or selection.basis
            currency = period["currency"] or selection.currency
            identity = (year, period_basis, currency)
            record = years.setdefault(identity, {"fiscal_year": year, "basis": period_basis, "currency": currency,
                                                 "end_month": period["month"], "fiscal_start": None, "fiscal_end": None, "restated": period["restated"],
                                                 "sources": set(), "amounts": {}, "amount_issues": {}, "provenance": {}, "warnings": [],
                                                 "observations": []})
            if record["end_month"] and period["month"] and record["end_month"] != period["month"]:
                raise ValueError(f"FY {year} has conflicting year-end months across selected statements")
            record["end_month"] = record["end_month"] or period["month"]
            for field, boundary in (("fiscal_start", "opening"), ("fiscal_end", "closing")):
                if record[field] and period[field] and record[field] != period[field]:
                    raise ValueError(f"FY {year} has conflicting exact fiscal {boundary} dates across selected statements")
                record[field] = record[field] or period[field]
            if record["restated"] != period["restated"]:
                record["warnings"].append(WORKBOOK_VINTAGE_WARNING)
            record["restated"] |= period["restated"]
            record["sources"].add(f"{report['file']} / {report['sheet']}")
            for position, label in digit_labels.items():
                value, cell = block.raw(period["position"], position)
                line_unit, line_currency, line_basis, conflict = line_scope[position]
                raw = raw_number(value)
                reason = mc.exclusion(report["kind"], label, raw)
                if not reason and (conflict or (line_currency or currency) != currency or (line_basis or period_basis) != period_basis):
                    reason = "Incompatible reporting scope"
                record["observations"].append({"statement": report["kind"], "reason": reason,
                    "source": {"file": report["file"], "sheet": report["sheet"], "cell": cell, "label": lines[position],
                               "unit": line_unit or period["unit"] or selection.unit, "raw": raw,
                               "raw_value": None if value is None else str(value)}})
            for field, position in selection.mapping.items():
                value, cell = block.raw(period["position"], position)
                name = lines[position]
                line_unit, line_currency, line_basis, conflict = line_scope[position]
                if conflict:
                    raise ValueError(f"{report['sheet']} {cell}: source line has conflicting units, currencies or reporting bases")
                unit = line_unit or period["unit"] or selection.unit
                if line_currency and line_currency != currency:
                    raise ValueError(f"{report['sheet']} {cell}: line currency differs from the confirmed statement currency")
                if line_basis and line_basis != period_basis:
                    raise ValueError(f"{report['sheet']} {cell}: line basis differs from the confirmed statement basis")
                amount, raw, raw_value, issue = mapped_source(value, field, unit, block.cell_issues.get(cell), reject_invalid=False)
                if issue == "missing_formula_cache":
                    record["warnings"].append(f"{report['file']} / {report['sheet']} {cell}: {name} has no cached formula value.")
                elif issue:
                    record["warnings"].append(f"{report['file']} / {report['sheet']} {cell}: {name} was not a usable monetary amount.")
                old = record["amounts"].get(field)
                if old is not None and amount is not None and not same_amount(old, amount):
                    raise ValueError(f"Conflicting {FIELDS[field]} values for FY {year} in the selected files. Choose one mapping.")
                if old is None and (amount is not None or field not in record["provenance"] or (issue and field not in record["amount_issues"])):
                    record["amounts"][field] = amount
                    record["amount_issues"].pop(field, None)
                    if issue:
                        record["amount_issues"][field] = issue
                    record["provenance"][field] = {"file": report["file"], "sheet": report["sheet"], "cell": cell,
                                                   "label": name, "unit": unit, "raw": raw,
                                                   "raw_value": raw_value}
    statements = []
    for record in years.values():
        source = " · ".join(sorted(record.pop("sources")))
        units = {item["unit"] for item in record["provenance"].values() if item["raw"] is not None}
        if len(units) > 1:
            record["warnings"].append("Source amounts use multiple declared units and were normalized to crores in the same currency.")
        statements.append({**record, "source": source[:2000], "warnings": list(dict.fromkeys(record["warnings"]))})
    return CompanyCase.model_validate({**config.model_dump(exclude={"blocks"}, exclude_unset=True), "statements": statements})
