import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from posixpath import normpath
from calendar import month_abbr, month_name
from typing import Literal

import pandas as pd
from defusedxml.ElementTree import fromstring
from pydantic import BaseModel, ConfigDict, Field

from openpyxl.utils import get_column_letter
from openpyxl.xml.constants import XLSM, XLSX, XLTM, XLTX

from .models import COLUMNS, FIELDS, METADATA, SIGNED, UNITS, CompanyCase, non_finite_amount, normalize_amount, number
from .period_labels import disclosed_period

MAX_ROWS = 5000
MAX_COLUMNS = 320
MAX_XLSX_ENTRIES = 3000
MAX_XLSX_EXPANDED = 70_000_000
MISSING = {"", "-", "--", "—", "–", "na", "n/a", "nil data", "nm", "not available", "#n/a"}
FORMULA_OR_ERROR = re.compile(rb'<(?:[\w.-]+:)?f(?=[\s>/])|\bt=["\']e["\']')


def label(value):
    return str(value).strip().lower().replace(" ", "_")


def financial_period(value):
    if isinstance(value, (date, datetime)):
        return value.year, value.month, False, value.date() if isinstance(value, datetime) else value, None
    raw = str(value).strip()
    revised = bool(re.search(r"\b(?:restated|revised)\b", raw, re.I))
    clean = re.sub(r"\s*[([]?\b(?:restated|revised|audited|comparative)\b[)\]]?\s*", " ", raw, flags=re.I).strip()
    match = re.fullmatch(r"(?:FY\s*)?(\d{4})(?:\.0)?", clean, flags=re.I)
    if match:
        return int(match[1]), None, revised, None, None
    match = re.fullmatch(r"FY\s*(\d{2})", clean, flags=re.I)
    if match:
        year = int(match[1])
        return year + (1900 if year >= 70 else 2000), None, revised, None, None
    match = re.fullmatch(r"([a-z]+)[ /–—-]+(\d{2}|\d{4})", clean, flags=re.I)
    if match:
        months = {name.lower(): i for names in (month_abbr, month_name) for i, name in enumerate(names) if i}
        if match[1].lower() in months:
            year = int(match[2]) + ((1900 if int(match[2]) >= 70 else 2000) if len(match[2]) == 2 else 0)
            return year, months[match[1].lower()], revised, None, None
    match = re.fullmatch(r"(?:FY\s*)?(\d{4})\s*[-/–—]\s*(\d{2}|\d{4})", clean, flags=re.I)
    if match and (int(match[1]) + 1) % (100 if len(match[2]) == 2 else 10000) == int(match[2]):
        return int(match[1]) + 1, None, revised, None, None
    start, end = disclosed_period(clean)
    if end:
        return end.year, end.month, revised, end, start
    raise ValueError("Unrecognized annual fiscal period")


def period_details(value):
    return financial_period(value)[:4]


def period_info(value):
    return period_details(value)[:3]


def fiscal_year(value):
    return period_info(value)[0]


def source_amount(value, field, unit):
    """Return normalized amount, finite source amount and availability reason."""
    if value is None or str(value).strip().lower() in MISSING:
        return None, None, None
    if non_finite_amount(value):
        return None, None, "non_finite"
    raw = None
    try:
        raw = number(value)
        if raw < 0 and field not in SIGNED:
            return None, raw, "invalid_input"
        return normalize_amount(raw, unit), raw, None
    except ValueError:
        return None, raw, "invalid_input"


def mapped_source(value, field, unit, override=None, *, reject_invalid=True):
    if override is not None:
        value, issue = override
        return None, None, None if value is None else str(value), issue
    amount, raw, issue = source_amount(value, field, unit)
    if reject_invalid and issue == "invalid_input":
        raise ValueError(f"{FIELDS[field]} is not a usable monetary amount for this unit")
    return amount, raw, None if value is None else str(value), issue


def table_cases(frame, mapping, filename="", sheet="CSV", header=None, first_row=2, row_numbers=None, cell_issues=None):
    if not 1 <= len(frame) <= MAX_ROWS:
        raise ValueError("Provide between 1 and 5,000 data rows")
    missing = (set(METADATA) - {"sector"}) - mapping.keys()
    if missing:
        raise ValueError("Map the metadata fields: " + ", ".join(sorted(missing)))
    if set(mapping) - set(COLUMNS) or any(type(i) is not int or not 0 <= i < frame.shape[1] for i in mapping.values()):
        raise ValueError("Invalid field mapping")
    monetary_columns = [col for name, col in mapping.items() if name in FIELDS]
    if len(monetary_columns) != len(set(monetary_columns)):
        raise ValueError("Map each source column to at most one financial field")
    groups = defaultdict(list)
    info = {}
    for i, row in enumerate(frame.itertuples(index=False, name=None), 1):
        source_row = row_numbers[i - 1] if row_numbers is not None else first_row + i - 1
        mapped = {field: row[index] for field, index in mapping.items()}
        if not any(str(value).strip() for value in mapped.values()):
            continue
        details = {key: str(mapped.get(key, "")).strip() for key in METADATA[:4]}
        key = details["universe"], details["symbol"].upper()
        if key in info and info[key] != {**details, "symbol": key[1]}:
            raise ValueError(f"Data row {i}: company metadata changed within a symbol")
        info[key] = {**details, "symbol": key[1]}
        try:
            year, month, restated, exact_end, exact_start = financial_period(mapped["fiscal_year"])
            selected_month = int(mapped.get("end_month") or 0) or None
            if month and selected_month and month != selected_month:
                raise ValueError("Closing month conflicts with the original fiscal period label")
            month = selected_month or month
            start, end = mapped.get("fiscal_start") or exact_start, mapped.get("fiscal_end") or exact_end
            if exact_start and start not in (exact_start, exact_start.isoformat()):
                raise ValueError("Fiscal start date conflicts with the original fiscal period label")
            if exact_end and end not in (exact_end, exact_end.isoformat()):
                raise ValueError("Fiscal end date conflicts with the original fiscal period label")
            unit = str(mapped.get("unit") or "crores").strip().lower()
            if unit not in UNITS:
                raise ValueError(f"Unknown reporting unit {unit}")
            amounts, provenance, issues = {}, {}, {}
            for field in FIELDS.keys() & mapped.keys():
                value = mapped[field]
                col = mapping[field]
                cell = f"{get_column_letter(col + 1)}{source_row}"
                amounts[field], raw, raw_value, issue = mapped_source(value, field, unit, (cell_issues or {}).get(cell))
                if issue:
                    issues[field] = issue
                if filename:
                    provenance[field] = {"file": filename, "sheet": sheet, "cell": cell,
                                         "label": str(header[col]) if header is not None else field, "unit": unit, "raw": raw,
                                         "raw_value": raw_value}
        except ValueError as exc:
            raise ValueError(f"Data row {i}: {exc}") from exc
        groups[key].append({"fiscal_year": year, "basis": str(mapped["basis"]), "source": str(mapped["source"]),
                            "currency": str(mapped.get("currency") or "INR").strip().upper(), "end_month": month,
                            "fiscal_start": start, "fiscal_end": end,
                            "restated": restated or str(mapped.get("restated", "")).lower() in ("1", "true", "yes"),
                            "amounts": amounts, "amount_issues": issues, "provenance": provenance})
    if not groups:
        raise ValueError("No company data was found")
    return [CompanyCase.model_validate({**info[key], "statements": rows}) for key, rows in groups.items()]


def csv_cases(content, filename=""):
    text = content.decode("utf-8-sig")
    records = csv.reader(io.StringIO(text), strict=True)
    original = next(records, [])
    header = [label(value) for value in original]
    if not header or len(set(header)) != len(header) or len(header) > MAX_COLUMNS:
        raise ValueError("CSV headers must be unique and within the column limit")
    data, positions = [], []
    while True:
        position = records.line_num + 1
        row = next(records, None)
        if row is None:
            break
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(header):
            raise ValueError(f"CSV row {position} does not match the header width")
        data.append(row)
        positions.append(position)
        if len(data) > MAX_ROWS:
            break
    return table_cases(pd.DataFrame(data, columns=header), {field: index for index, field in enumerate(header) if field in COLUMNS},
                       filename, header=original, row_numbers=positions)


def excel_file(content, filename):
    suffix = Path(filename).suffix.lower()
    if suffix not in (".xls", ".xlsx"):
        raise ValueError("Use an .xlsx or .xls workbook")
    if suffix == ".xlsx":
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_XLSX_ENTRIES or sum(item.file_size for item in entries) > MAX_XLSX_EXPANDED:
                raise ValueError("Expanded workbook exceeds the workbook size limit")
    try:
        book = pd.ExcelFile(io.BytesIO(content), engine="openpyxl" if suffix == ".xlsx" else "xlrd")
    except (OSError, RuntimeError) as exc:
        raise ValueError("The file could not be read as a supported workbook") from exc
    if len(book.sheet_names) > 35:
        book.close()
        raise ValueError("Use a workbook with at most 35 sheets")
    return book


def sheet_frame(book, sheet, skip=0, take=MAX_ROWS + 1):
    if sheet not in book.sheet_names:
        raise ValueError("Unknown sheet")
    return pd.read_excel(book, sheet_name=sheet, header=None, skiprows=skip, nrows=take, keep_default_na=False,
                         dtype=object, usecols=lambda col: isinstance(col, int) and col < MAX_COLUMNS)


def workbook_cell_issues(content, filename, sheets):
    """Record worksheet errors and uncached formulas without reading formula text into the app."""
    if Path(filename).suffix.lower() != ".xlsx":
        return {}
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        manifest = fromstring(archive.read("[Content_Types].xml"))
        part_name = next((item.get("PartName") for item in manifest
                          if item.get("ContentType") in (XLSX, XLSM, XLTX, XLTM) and item.get("PartName")), None)
        work_part = PurePosixPath((part_name or "/xl/workbook.xml").lstrip("/"))
        workbook = fromstring(archive.read(work_part.as_posix()))
        relation_part = work_part.parent / "_rels" / (work_part.name + ".rels")
        relations = fromstring(archive.read(relation_part.as_posix()))
        parts = {item.attrib["Id"]: item.attrib["Target"] for item in relations if
                 item.get("Type", "").endswith("/worksheet") and item.get("TargetMode") != "External"}
        result = {}
        for sheet in workbook.findall("./{*}sheets/{*}sheet"):
            name = sheet.attrib["name"]
            relationship = next((value for attr, value in sheet.attrib.items() if attr.endswith("}id")), None)
            if name not in sheets or relationship not in parts:
                continue
            target = parts[relationship]
            part = normpath((work_part.parent / target).as_posix()).lstrip("/")
            xml = archive.read(part)
            if not FORMULA_OR_ERROR.search(xml):
                continue
            issues = {}
            for cell in fromstring(xml).findall("./{*}sheetData/{*}row/{*}c"):
                coordinate = cell.get("r")
                match = re.fullmatch(r"[A-Z]{1,3}([1-9][0-9]*)", coordinate or "")
                if not match or int(match[1]) > MAX_ROWS:
                    continue
                value = cell.findtext("{*}v")
                if cell.find("{*}f") is not None and not value and cell.find("{*}is") is None:
                    issues[coordinate] = (None, "missing_formula_cache")
                elif cell.get("t") == "e":
                    issues[coordinate] = (value, None if str(value).lower() in MISSING else "invalid_input")
            if issues:
                result[name] = issues
        return result


def json_text(value):
    return "" if value is None else str(value)


def preview_excel(content, filename, sheet=None, header_row=1):
    with excel_file(content, filename) as book:
        name = sheet or book.sheet_names[0]
        frame = sheet_frame(book, name, header_row - 1, 9)
        values = [[json_text(cell)[:180] for cell in row] for row in frame.itertuples(index=False, name=None)]
        return {"sheets": book.sheet_names, "sheet": name, "headers": values[0] if values else [], "rows": values[1:]}


class TableMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    layout: Literal["table"]
    sheet: str
    header_row: int = Field(default=1, ge=1, le=MAX_ROWS)
    columns: dict[str, int]


class PeriodMap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fiscal_year: int
    basis: Literal["Consolidated", "Standalone"]
    source: str
    columns: dict[str, int]
    currency: str = "INR"
    unit: str = "crores"
    end_month: int | None = None
    fiscal_start: date | None = None
    fiscal_end: date | None = None


class FieldRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: str
    row: int = Field(ge=1, le=MAX_ROWS)


class StatementMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    layout: Literal["statements"]
    company: str
    symbol: str
    universe: Literal["Listed", "IPO"]
    sector: str = "Unknown"
    periods: list[PeriodMap] = Field(min_length=1)
    field_rows: dict[str, FieldRow]


def excel_cases(content, filename, raw_mapping):
    data = json.loads(raw_mapping)
    if not isinstance(data, dict):
        raise ValueError("Provide an Excel field mapping")
    with excel_file(content, filename) as book:
        if data.get("layout") == "table":
            mapping = TableMapping.model_validate(data)
            frame = sheet_frame(book, mapping.sheet, mapping.header_row, MAX_ROWS + 1)
            headers = sheet_frame(book, mapping.sheet, mapping.header_row - 1, 1)
            issues = workbook_cell_issues(content, filename, {mapping.sheet})
            return table_cases(frame, mapping.columns, filename, mapping.sheet,
                               (headers.iloc[0].tolist() + [""] * frame.shape[1]) if len(headers) else None,
                               mapping.header_row + 1, cell_issues=issues.get(mapping.sheet))
        mapping = StatementMapping.model_validate(data)
        if not mapping.field_rows or set(mapping.field_rows) - FIELDS.keys():
            raise ValueError("Map at least one valid financial field")
        max_rows = defaultdict(int)
        for field in mapping.field_rows.values():
            max_rows[field.sheet] = max(max_rows[field.sheet], field.row)
        sheets = {name: sheet_frame(book, name, take=rows) for name, rows in max_rows.items()}
        cell_issues = workbook_cell_issues(content, filename, sheets)
        result = []
        for period in mapping.periods:
            amounts, provenance, issues = {}, {}, {}
            used_cells = set()
            if period.unit not in UNITS:
                raise ValueError("Unknown reporting unit")
            for key, field in mapping.field_rows.items():
                frame = sheets[field.sheet]
                col = period.columns.get(field.sheet)
                if col is None or col < 1 or col > MAX_COLUMNS:
                    raise ValueError(f"Select a value column for {field.sheet} in FY{period.fiscal_year}")
                value = frame.iat[field.row - 1, col - 1] if field.row <= len(frame) and col <= frame.shape[1] else None
                cell = f"{get_column_letter(col)}{field.row}"
                if (field.sheet, cell) in used_cells:
                    raise ValueError("Map each source cell to at most one financial field")
                used_cells.add((field.sheet, cell))
                amounts[key], raw, raw_value, issue = mapped_source(value, key, period.unit, cell_issues.get(field.sheet, {}).get(cell))
                if issue:
                    issues[key] = issue
                provenance[key] = {"file": filename, "sheet": field.sheet, "cell": cell,
                                   "label": str(frame.iat[field.row - 1, 0]) if field.row <= len(frame) else key,
                                   "unit": period.unit, "raw": raw, "raw_value": raw_value}
            result.append({**period.model_dump(exclude={"columns", "unit"}), "amounts": amounts, "amount_issues": issues,
                           "provenance": provenance})
        return [CompanyCase.model_validate({**mapping.model_dump(include={"company", "symbol", "universe", "sector"}), "statements": result})]


def excel_digit_values(content, filename, sheet, column, first_row):
    with excel_file(content, filename) as book:
        frame = pd.read_excel(book, sheet_name=sheet, header=None, skiprows=first_row - 1, nrows=20001,
                              keep_default_na=False, dtype=object, usecols=[column - 1])
    return frame.iloc[:, 0].tolist()


def csv_digit_values(content):
    rows = csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True)
    header = next(rows, [])
    if len(header) != 1 or label(header[0]) != "amount":
        raise ValueError("Digit CSV must have one column named amount")
    values = []
    for index, row in enumerate(rows, 2):
        if len(row) > 1:
            raise ValueError(f"Expected a single amount on row {index}")
        if row:
            values.append(row[0])
        if len(values) > 20000:
            raise ValueError("Digit uploads are limited to 20,000 amounts")
    return values
