"""Project existing results into an inspectable, scoped evidence ledger."""

import json
import re

from .analysis import reconcile, statement_digits
from .brief_contracts import BriefEvidence, BriefSource, EvidenceFact
from .brief_semantics import evidence_trends

MAX_BRIEF_YEARS = 5
GROWTH_FIELDS = {"REC", "INV", "ACC", "REC_GROWTH", "INV_GROWTH", "SALES_GROWTH"}
SIGNAL_FIELDS = {
    "CASH": ("operating_cash_flow", "profit"), "REC": ("receivables", "revenue"),
    "INV": ("inventory", "cost_of_sales"), "ACC": ("profit", "operating_cash_flow", "total_assets"),
    "LEV": ("debt", "total_assets"), "WC": ("working_capital",), "CFO_LTB": ("operating_cash_flow", "long_term_debt"),
    "CFO_DEBT": ("operating_cash_flow", "debt"), "CFO_CL": ("operating_cash_flow", "current_liabilities"),
    "REC_GROWTH": ("receivables",), "INV_GROWTH": ("inventory",), "SALES_GROWTH": ("revenue",),
}


def prepare_evidence(case, analysis, synthetic):
    basis, currency = analysis["series"].split(":")
    periods = analysis["periods"]
    rows = {row.fiscal_year: row for row in case.statements if row.series == analysis["series"]}
    facts = []

    def add(key, label, year=None, *, value=None, unit=None, status="context", reason=None, note=None, inputs=(),
            operator=None, threshold=None, receivables_lead=None):
        sources = {}
        for item in inputs:
            for source in item["sources"]:
                location = (item["year"], source["file"], source["sheet"], source["cell"])
                sources.setdefault(location, BriefSource(year=item["year"], **{
                    field: source[field] for field in ("file", "sheet", "cell", "label", "unit")
                }))
        facts.append(EvidenceFact(id=f"FY{year}.{key}" if year else key, year=year, label=label, value=value,
                                 unit=unit, status=status, reason_code=reason, note=note, review_operator=operator,
                                 review_threshold=threshold, sources=list(sources.values())[:6], receivables_lead=receivables_lead))

    def metric(item, year, key, inputs=(), *, receivables_lead=None):
        value = item["value"]
        add(key, item["label"], year, value=value, unit=item["unit"],
            status="unavailable" if value is None else "flagged" if item["flagged"] is True else "observation",
            reason=item["reason_code"], inputs=inputs,
            operator={"above": ">", "below": "<"}.get(item["direction"]), threshold=item["threshold"],
            note=f"Review when {item['direction']} {item['threshold']}." if item["threshold"] is not None else None,
            receivables_lead=receivables_lead)

    def digits(key, label, report, year=None, descriptive=False):
        if report is None:
            add(key, label, year, status="unavailable", note="No suitable observations for this selection.")
            return
        add(key, label, year, value=report["statistic"], unit="KS D", reason=report["reason_code"],
            status="flagged" if report["flagged"] is True else "unavailable" if report["statistic"] is None else "observation",
            note=(f"n={report['n']}; discrete p={report['p_value']}; alpha={report['alpha']}; "
                  f"coursework D={report['coursework_d']}; coursework cutoff={report['coursework_cutoff']}. "
                  + ("Statement disclosures are descriptive only." if descriptive else
                     "Inference unavailable for this sample." if not report["suitable"] else "Reviewed transaction sample.")))

    for period in periods:
        year = period["year"]
        inputs = {item["field"]: item for item in period["financial_inputs"]}
        model = period["beneish"]
        add("BENEISH", "FAL Beneish M-Score", year, value=model["score"], reason=model["reason_code"],
            status="unavailable" if model["score"] is None else "flagged" if model["flagged"] else "observation",
            operator=">", threshold=model["threshold"],
            note=f"{model['status']}; threshold > {model['threshold']}; comparable prior FY {period['prior_year']}.")
        for item in model["indices"]:
            metric(item, year, "BENEISH." + item["id"], item["inputs"])
        model = period["altman"]
        if model:
            add("ALTMAN", "Altman distress score", year, value=model["score"], reason=model["reason_code"],
                status="unavailable" if model["score"] is None else "flagged" if model["zone"] == "Distress" else "observation",
                note=f"{model['model']}; {model['status']}; eligible issuer: {model['applicability']}; zone: {model['zone']}.")
            for item in model["components"]:
                metric(item, year, "ALTMAN." + item["id"], item["inputs"])
        for item in period["signals"] + period["supplementary"]:
            if item["id"] in SIGNAL_FIELDS:
                fields = SIGNAL_FIELDS[item["id"]]
                sources = [inputs[field] for field in fields]
                prior = rows.get(period["prior_year"])
                if item["id"] in GROWTH_FIELDS and prior:
                    sources.extend({"year": prior.fiscal_year, "sources": [prior.provenance[field].model_dump()]}
                                   for field in fields if field in prior.provenance)
                lead = None
                comparison = period.get("receivables_comparison")
                if item["id"] == "REC" and comparison and comparison["investigation_lead"]:
                    lead = {**{key: comparison[key] for key in ("methodology_id", "scope", "receivables_growth", "revenue_growth")},
                            "prior_year": period["prior_year"]}
                metric(item, year, item["id"], sources, receivables_lead=lead)
        for field, key in (("operating_cash_flow", "cfo"), ("profit", "pat")):
            source = inputs[field]
            add(key.upper(), source["label"], year, value=period[key], unit="crores",
                status="unavailable" if period[key] is None else "observation",
                reason=source["reason_code"], inputs=[source])
        add("REVIEW", "Deterministic financial review score", year, value=period["review_score"],
            status="unavailable" if period["review_score"] is None else "observation",
            reason=period["review_reason_code"],
            note=f"{period['priority']}; {period['flag_count']} signals flagged; {period['coverage']} evaluated.")
        for entry in period["interpretations"]:
            add("CONTEXT." + entry["code"], entry["title"], year, note=entry["message"],
                status="favourable" if entry["tone"] == "potentially_favourable" else
                       "warning" if entry["tone"] == "review" else "context")
        missing = [item["label"] for item in inputs.values() if item["status"] == "missing"]
        if missing:
            add("MISSING", "Unavailable financial inputs", year, status="unavailable", note=", ".join(missing))
        for index, warning in enumerate(reconcile(rows[year].model_copy(update={"warnings": []})), start=1):
            add(f"CHECK.{index}", "Financial statement validation", year, status="warning", note=warning)

    history = analysis["digit_history"]
    for item in history["annual"]:
        digits("KS.ANNUAL", "Annual Benford transaction sample", item["result"], item["year"])
    if history["pooled"]:
        digits("KS.POOLED", "Pooled Benford transaction sample", history["pooled"])
    else:
        add("KS.POOLED", "Pooled Benford transaction sample", status="unavailable",
            reason=history["pool_reason_code"], note=history["pool_reason"])
    if any(rows[p["year"]].observations for p in periods):
        for name in ("Balance sheet", "Profit and loss", "Cash flow"):
            report = statement_digits(case, analysis["series"], name, periods[0]["year"], periods[-1]["year"])
            digits("KS." + name.upper().replace(" ", "_"), name + " statement digit summary", report["result"], descriptive=True)
    for index, diagnostic in enumerate(analysis["diagnostics"], start=1):
        add(f"SCOPE.{index}", "Reporting comparability", note=diagnostic)
    return BriefEvidence(company=case.company, sector=case.sector, synthetic=synthetic, basis=basis,
                         currency=currency, years=[period["year"] for period in periods], facts=facts,
                         trends=evidence_trends(facts, periods))


def provider_input(evidence, *, level=0):
    """Dictionary-encode repeated labels and notes, preserving exact citation IDs and results."""
    document = evidence.model_dump(mode="json", exclude={"facts", "trends"})
    document.update(columns=["id", "value", "status", "reason_code", "note_index"], metrics={}, facts=[])
    notes = {}
    cells = {}
    seen = set()
    latest = evidence.years[-1] if evidence.years else None
    positions = {}
    for fact in evidence.facts:
        metric = fact.id.split(".", 1)[1] if fact.year is not None else fact.id
        if (level >= 2 and fact.year is not None and fact.year != latest and fact.status == "observation"
                and metric in {"CFO_DEBT", "CFO_LTB", "SALES_GROWTH"}):
            continue
        document["metrics"][metric] = [fact.label, fact.unit]
        if fact.review_operator is not None and fact.review_threshold is not None:
            document["metrics"][metric].extend([fact.review_operator, fact.review_threshold])
        wire_note = fact.note if not (fact.review_operator and fact.note and fact.note.startswith("Review when ")) else None
        note = notes.setdefault(wire_note, len(notes)) if wire_note else None
        row = [fact.id, fact.value, fact.status, fact.reason_code, note]
        while row[-1] is None:
            row.pop()
        positions[fact.id] = len(document["facts"])
        document["facts"].append(row)
        if level == 0 and len(cells) < 8:
            for source in fact.sources:
                coordinate = (source.year, source.cell, source.unit)
                if coordinate not in seen and re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}", source.cell):
                    cells[fact.id] = coordinate
                    seen.add(coordinate)
                    break
    if notes:
        document["notes"] = list(notes)
    if cells:
        document["cells"] = cells
    if evidence.trends is not None:
        document["semantic"] = 1
        document["trends"] = [
            [positions[item.previous_id], positions[item.current_id], item.direction,
             item.change, item.change_pct, item.signs, item.limitation]
            for item in evidence.trends if item.previous_id in positions and item.current_id in positions
        ]
    return json.dumps(document, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def input_facts(user_message):
    document = json.loads(user_message)
    return [dict(zip(document["columns"], row)) for row in document["facts"]]
