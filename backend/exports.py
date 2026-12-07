import csv
import io
import re
from math import isfinite

from openpyxl import Workbook
from openpyxl.cell.cell import ERROR_CODES

from .analysis import analyze, history_series
from .models import DOCUMENTED_FIELDS, FIELDS

CSV_MEDIA = "text/csv"
XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
XML_UNSUPPORTED = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

COLUMNS = ["record", "company", "symbol", "universe", "dataset", "basis", "currency", "year", "prior_year", "prior_filing", "id", "label",
           "value", "unit", "threshold", "direction", "flagged", "coefficient", "contribution", "formula",
           "explanation", "warning", "filing", "file", "sheet", "cell", "source_label", "source_unit", "raw_amount",
           "digit_count", "expected_frequency", "cumulative_gap", "sample_n", "ks_d", "ks_p", "alpha", "trials",
           "status", "zone", "safe_boundary", "raw_source_value", "reason_code", "contribution_reason_code", "statistic_reason_code",
           "interpretation_tone", "related_metrics"]


def safe_cell(value):
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, str) and re.match(r"^[\s\ufeff]*[=+@-]", value):
        return "'" + value
    return value


def render_xlsx(rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Financial Analysis"
    sheet.append(COLUMNS)
    for row_number, row in enumerate(rows, 2):
        # Blank cells are omitted from the file by the writer. Avoid allocating them first.
        cells = {}
        literal_errors = []
        for column, value in enumerate(row, 1):
            if value is None:
                continue
            if isinstance(value, str):
                # Preserve XML-incompatible characters as readable escapes without changing the source record.
                value = XML_UNSUPPORTED.sub(lambda match: f"\\u{ord(match[0]):04x}", value)
                if value in ERROR_CODES:
                    literal_errors.append(column)
            cells[column] = value
        sheet.append(cells)
        for column in literal_errors:
            sheet.cell(row_number, column).data_type = "s"
    sheet.freeze_panes = "I2"
    sheet.auto_filter.ref = sheet.dimensions
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def export_case(case, format_, series=None, start=None, end=None, synthetic=False, *, analyzer=analyze):
    if format_ not in {"csv", "xlsx"}:
        raise ValueError("Export format must be CSV or XLSX")
    rows = []
    common = {"company": case.company, "symbol": case.symbol, "universe": case.universe,
              "dataset": "Synthetic demo" if synthetic else "Saved case"}

    def add(record, basis, currency, **details):
        row = {**common, "record": record, "basis": basis, "currency": currency, **details}
        rows.append([safe_cell(row.get(column)) for column in COLUMNS])

    def add_digits(year, report, record, basis=None, currency=None):
        for item in report["digits"]:
            add(record, basis, currency, year=year, id=item["digit"], label=report["name"],
                filing=report["source"], value=item["observed"] if report["n"] else None, flagged=report["flagged"],
                digit_count=item["count"], expected_frequency=item["expected"], cumulative_gap=item["cumulative_gap"],
                sample_n=report["n"], ks_d=report["statistic"], ks_p=report["p_value"], alpha=report["alpha"],
                trials=report["trials"], reason_code=report["reason_code"], statistic_reason_code=report["statistic_reason_code"],
                warning=" · ".join(filter(None, [report["reason"], *report["reasons"]])))

    groups = [group for group in history_series(case) if not series or group[0].series == series]
    for group in groups:
        if not any((start is None or row.fiscal_year >= start) and (end is None or row.fiscal_year <= end) for row in group):
            continue
        basis, currency = group[0].basis, group[0].currency
        result = analyzer(case, series=group[0].series, start=start, end=end)
        years = {item.fiscal_year: item for item in group}
        for warning in result["diagnostics"]:
            add("Validation", basis, currency, warning=warning)
        for period in result["periods"]:
            year = period["year"]
            row = years[year]
            predecessor = years.get(period["prior_year"])
            context = {"year": year, "prior_year": period["prior_year"], "filing": row.source,
                       "prior_filing": predecessor.source if predecessor else None}
            if row.fiscal_end is not None:
                add("Fiscal period", basis, currency, **context, id="FISCAL_DATES",
                    explanation=f"Start {row.fiscal_start or 'unavailable'} · End {row.fiscal_end}")
            for field, item in row.documented_inputs.items():
                if item is not None:
                    add("Documented input", basis, currency, year=year, id=field, label=DOCUMENTED_FIELDS[field],
                        value=item.crores, unit="crores", source_unit=item.unit, raw_amount=item.raw, filing=item.reference,
                        status="Evidence only")
            model = period["beneish"]
            add("Beneish", basis, currency, **context, id="M_SCORE", value=model["score"], threshold=model["threshold"],
                direction="above", flagged=model["flagged"], status=model["status"], explanation="FAL model requires all eight components",
                reason_code=model["reason_code"], warning=model["reason"])
            altman = period["altman"]
            if altman:
                add("Altman", basis, currency, **context, id=altman["variant"], label=altman["model"], value=altman["score"],
                    threshold=altman["distress"], direction="below", safe_boundary=altman["safe"], status=altman["status"],
                    zone=altman["zone"], warning=altman["reason"], reason_code=altman["reason_code"])
                for component in altman["components"]:
                    add("Altman ratio", basis, currency, **context, **{key: component[key] for key in
                        ("id", "label", "value", "unit", "coefficient", "contribution", "formula", "reason_code",
                         "contribution_reason_code")}, warning=component["unavailable_reason"] or
                        ("Non-finite weighted contribution." if component["contribution_reason_code"] else None))
                if altman["market_equity"]:
                    entry = altman["market_equity"]
                    add("Manual market equity", basis, currency, year=year, value=entry["value"], unit="crores",
                        filing=entry["source"], explanation=f"As of {entry['as_of']}")
            add("Review", basis, currency, **context, id="REVIEW_SCORE", value=period["review_score"], label=period["priority"],
                reason_code=period["review_reason_code"],
                explanation=f"{period['flag_count']} flagged, {period['coverage']} rules evaluated")
            for metric in [*model["indices"], *period["signals"], *period["supplementary"]]:
                add("Ratio", basis, currency, **context, **{column: metric.get(column) for column in
                    ("id", "label", "value", "unit", "threshold", "direction", "flagged", "coefficient",
                     "contribution", "formula", "explanation", "reason_code", "contribution_reason_code")},
                    warning=metric["unavailable_reason"] or ("Non-finite weighted contribution." if metric.get("contribution_reason_code") else None))
            for interpretation in period["interpretations"]:
                add("Financial interpretation", basis, currency, **context, id=interpretation["code"], label=interpretation["title"],
                    explanation=interpretation["message"], interpretation_tone=interpretation["tone"],
                    related_metrics=" · ".join(interpretation["related_metrics"]))
            comparison = period["receivables_comparison"]
            method = comparison["methodology_id"]
            add("Descriptive observation", basis, currency, **context, id=method, label="Receivables versus revenue growth",
                value=comparison["value"], unit=comparison["unit"], formula=comparison["formula"],
                explanation=f"{comparison['id']} · {comparison['scope'] or 'Unavailable scope'}",
                status="Unavailable" if comparison["value"] is None else "Descriptive investigation lead"
                if comparison["investigation_lead"] else "Descriptive", reason_code=comparison["reason_code"],
                warning=comparison["reason"], related_metrics="REC · REC_GROWTH · SALES_GROWTH")
            if comparison["value"] is not None:
                for field, label in (("receivables_growth", "Net trade receivables growth"), ("revenue_growth", "Net operating revenue growth")):
                    add("Observation component", basis, currency, **context, id=method, label=label, value=comparison[field], unit="percent")
            for entry in comparison["inputs"]:
                for trace in entry["sources"] or [{}]:
                    add("Observation operand", basis, currency, year=entry["year"], prior_year=period["prior_year"],
                        filing=entry["filing"], id=method, label=entry["label"], value=entry["value"], unit="crores",
                        explanation=f"Observation FY {year}", reason_code=entry["reason_code"],
                        **{column: trace.get(key) for column, key in (("file", "file"), ("sheet", "sheet"), ("cell", "cell"),
                          ("source_label", "label"), ("source_unit", "unit"), ("raw_amount", "raw"), ("raw_source_value", "raw_value"))})
            inputs = {entry["field"]: entry for entry in period["financial_inputs"]}
            for field, label in FIELDS.items():
                trace = row.provenance.get(field)
                add("Source amount", basis, currency, **context, id=field, label=label, value=row.amounts.get(field), unit="crores",
                    reason_code=inputs[field]["reason_code"] if row.amounts.get(field) is None else None,
                    warning=inputs[field]["reason"] if row.amounts.get(field) is None else None,
                    **({"file": trace.file, "sheet": trace.sheet, "cell": trace.cell,
                        "source_label": trace.label, "source_unit": trace.unit, "raw_amount": trace.raw,
                        "raw_source_value": trace.raw_value} if trace else {}))
            for entry in period["financial_inputs"]:
                if entry["status"] == "derived":
                    add("Derived amount", basis, currency, **context, id=entry["field"], label=entry["label"],
                        value=entry["value"], unit="crores", formula=entry["formula"],
                        explanation=" · ".join(f"{trace['file']} / {trace['sheet']}!{trace['cell']}" for trace in entry["sources"]))
            for warning in period["warnings"]:
                add("Validation", basis, currency, **context, warning=warning)
        digit = result["digit_history"]
        reports = [(item["year"], item["result"], "Benford annual") for item in digit["annual"]]
        if digit["pooled"]:
            reports.append((None, digit["pooled"], "Benford pooled"))
        if digit["pool_reason"]:
            add("Validation", basis, currency, id="BENFORD_POOL", warning=digit["pool_reason"], reason_code=digit["pool_reason_code"])
        for year, report, record in reports:
            add_digits(year, report, record, basis, currency)
        if result["benford"] and group is groups[0] and not series and start is None and end is None:
            add_digits(None, result["benford"], "Benford unassigned")
    if not rows:
        raise ValueError("No financial years match this export selection")
    if format_ == "csv":
        stream = io.StringIO()
        csv.writer(stream).writerows([COLUMNS, *rows])
        return stream.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8"
    return render_xlsx(rows), XLSX_MEDIA


def export_revisions(report):
    stream = io.StringIO()
    writer = csv.writer(stream)
    trace_keys = ("file", "sheet", "cell", "label", "unit", "raw", "raw_value")
    headers = ["case_id", "revision_id", "archived_at", "fiscal_year", "basis", "currency", "unit",
                     "record", "field", "label", "change", "previous", "current", "absolute_change",
                     "percentage_change", "percentage_reason", "previous_reason_code", "current_reason_code",
                     *[f"{side}_{key}" for side in ("previous", "current") for key in trace_keys]]
    writer.writerow(headers)

    for item in report["items"]:
        previous, current = item["previous"], item["current"]
        context = [report["case_id"], item["revision_id"], item["archived_at"], previous["fiscal_year"],
                   previous["basis"], previous["currency"], "crores"]

        def write(*columns):
            writer.writerow([*map(safe_cell, [*context, *columns]), *[""] * (len(headers) - len(context) - len(columns))])

        for field, label in (("source", "Source as saved"), ("end_month", "Fiscal closing month"),
                             ("restated", "Stored restated marker")):
            write("metadata", field, label, None, previous[field], current[field] if current else None)
        for field, label in (("fiscal_start", "Disclosed fiscal start"), ("fiscal_end", "Disclosed fiscal end")):
            old, new = previous.get(field), (current or {}).get(field)
            if old is not None or new is not None:
                write("metadata", field, label, None, old, new)
        old_inputs = previous.get("documented_inputs", {})
        new_inputs = (current or {}).get("documented_inputs", {})
        for field in DOCUMENTED_FIELDS:
            if field not in old_inputs and field not in new_inputs:
                continue
            old, new = old_inputs.get(field) or {}, new_inputs.get(field) or {}
            for attr in ("raw", "unit", "reference"):
                write("documented_input", f"{field}_{attr}", f"{DOCUMENTED_FIELDS[field]} ({attr})",
                      None, old.get(attr), new.get(attr))
        for field in ("value", "as_of", "source"):
            old = previous["market_equity"] or {}
            new = (current["market_equity"] if current else None) or {}
            if old or new:
                write("metadata", f"market_equity_{field}", f"Market equity {field}", None, old.get(field), new.get(field))
        for side in ("previous", "current"):
            for warning in item[f"{side}_reconciliation"]:
                write("warning", side, warning)
        for field in item["fields"]:
            traces = [field["previous_source"], field["current_source"]]
            write("amount", *[field[key] for key in ("field", "label", "change", "previous", "current", "absolute_change",
                  "percentage_change", "percentage_reason", "previous_reason_code", "current_reason_code")],
                  *[getattr(trace, key, None) for trace in traces for key in trace_keys])
    return stream.getvalue().encode("utf-8-sig")
