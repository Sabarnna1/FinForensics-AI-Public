"""Build scoped, prevalidated findings from deterministic evidence for ranking."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json

from .brief_contracts import (
    MAX_FINDING_CITATIONS, MAX_SECTION_FINDINGS, BriefCoverage, CitedFinding, FinancialBrief,
)
from .brief_semantics import comparable_receivables_lead, concern_anchor, metric_id, render_claim, threshold_relation


@dataclass(frozen=True)
class FindingCandidate:
    id: str
    section: str
    intent: str
    finding: CitedFinding


@dataclass(frozen=True)
class CandidateRegistry:
    candidates: tuple[FindingCandidate, ...]
    executive_summary: CitedFinding | None
    data_limitations: tuple[CitedFinding, ...]


def build_registry(evidence, user):
    document = json.loads(user)
    positions = {row[0]: index for index, row in enumerate(document["facts"])}
    facts = sorted((fact for fact in evidence.facts if fact.id in positions), key=lambda fact: -(fact.year or 0))
    visible = {fact.id: fact for fact in facts}
    measured = {}
    for fact in facts:
        if fact.value is not None:
            measured.setdefault(metric_id(fact.id), fact)
    tag = sha256(user.encode("utf-8")).hexdigest()[:8]
    candidates = []
    counts = Counter()

    def render(section, intent, citations):
        return CitedFinding(text=render_claim(intent, citations, evidence, section),
                            evidence_ids=[fact.id for fact in citations])

    def add(section, intent, *citations):
        if counts[section] >= MAX_SECTION_FINDINGS:
            return
        finding = render(section, intent, citations)
        candidates.append(FindingCandidate(f"C{len(candidates) + 1:02d}-{tag}", section, intent, finding))
        counts[section] += 1

    concerns = {}
    for fact in facts:
        if concern_anchor(fact):
            concerns.setdefault(metric_id(fact.id), fact)
    for fact in list(concerns.values())[:MAX_SECTION_FINDINGS]:
        add("key_concerns", threshold_relation(fact) or "review", fact)
    for fact in facts:
        if fact.status == "favourable":
            add("favourable_observations", "favourable_context", fact)

    # Offer the latest available comparable pair per metric in the selected range.
    seen_trends = set()
    for trend in sorted(evidence.trends or [], key=lambda trend: trend.current_id, reverse=True):
        metric = metric_id(trend.current_id)
        if (metric not in seen_trends and trend.direction != "unavailable"
                and trend.current_id in visible and trend.previous_id in visible):
            add("historical_trends", trend.direction, visible[trend.previous_id], visible[trend.current_id])
            seen_trends.add(metric)

    for metric in ("CASH", "BENEISH.DSRI", "BENEISH.TATA"):
        fact = measured.get(metric)
        if fact is not None and threshold_relation(fact) is not None:
            add("earnings_quality", threshold_relation(fact), fact)
    for metric in ("BENEISH.DSRI", "CASH"):
        prior = next((fact for fact in facts if metric_id(fact.id) == metric and fact != measured.get(metric)
                      and threshold_relation(fact) is not None), None)
        if prior is not None:
            add("earnings_quality", threshold_relation(prior), prior)
    for metric in ("BENEISH.SGI", "ACC"):
        fact = measured.get(metric)
        if fact is not None and threshold_relation(fact) is not None:
            add("earnings_quality", threshold_relation(fact), fact)
    if "ALTMAN" in measured:
        add("financial_distress", "distress_context", measured["ALTMAN"])

    receivables_lead = next((fact for fact in facts if comparable_receivables_lead(fact)), None)
    for section, intent, metrics in (
        ("alternative_explanations", "billing_hypothesis", ("BENEISH.DSRI", "REC", "REC_GROWTH")),
        ("alternative_explanations", "timing_hypothesis", ("CASH", "CFO", "BENEISH.TATA", "ACC", "PAT", "WC")),
        ("investigation_questions", "receivables_context", ("BENEISH.DSRI", "REC", "REC_GROWTH")),
        ("investigation_questions", "cash_reconciliation", ("CASH", "CFO", "PAT", "WC")),
        ("investigation_questions", "sales_context", ("BENEISH.SGI", "SALES_GROWTH")),
        ("investigation_questions", "accrual_context", ("BENEISH.TATA", "ACC")),
    ):
        if receivables_lead is not None and intent in {"billing_hypothesis", "receivables_context"}:
            add(section, "receivables_growth_gap" if intent == "receivables_context" else intent, receivables_lead)
            continue
        fact = next((measured[metric] for metric in metrics if metric in measured), None)
        if fact is not None:
            add(section, intent, fact)
    if facts and not counts["investigation_questions"]:
        add("investigation_questions", "review", facts[0])

    summary_facts = list(concerns.values())[:2] or list(measured.values())[:2] or facts[:1]
    summary_intent = "unavailable" if summary_facts and summary_facts[0].status == "unavailable" else "review"
    summary = render("executive_summary", summary_intent, summary_facts) if summary_facts else None
    unavailable = [fact for fact in facts if fact.status == "unavailable"]
    cap = MAX_SECTION_FINDINGS * MAX_FINDING_CITATIONS
    limitations = [
        render("data_limitations", "unavailable", unavailable[offset:offset + MAX_FINDING_CITATIONS])
        for offset in range(0, min(len(unavailable), cap), MAX_FINDING_CITATIONS)
    ]
    if len(unavailable) > cap:
        last = limitations[-1]
        limitations[-1] = CitedFinding(
            text=f"{last.text} The scoped ledger contains {len(unavailable) - cap} additional unavailable records.",
            evidence_ids=last.evidence_ids,
        )
    if len(limitations) < MAX_SECTION_FINDINGS:
        scope = [fact for fact in facts if fact.id.startswith("SCOPE.")][:MAX_FINDING_CITATIONS]
        if scope:
            limitations.append(CitedFinding(
                text="Review the cited reporting comparability notes before interpreting cross-period changes.",
                evidence_ids=[fact.id for fact in scope],
            ))

    document["candidates"] = [
        [candidate.id, candidate.section, candidate.intent, [positions[id_] for id_ in candidate.finding.evidence_ids]]
        for candidate in candidates
    ]
    return json.dumps(document, ensure_ascii=False, separators=(",", ":"), allow_nan=False), CandidateRegistry(
        tuple(candidates), summary, tuple(limitations),
    )


def assemble_report(registry, selected):
    sections = {name: [] for name in FinancialBrief.model_fields if name != "executive_summary"}
    for candidate in selected:
        sections[candidate.section].append(candidate.finding)

    selected_ids = {candidate.id for candidate in selected}
    supplemented = {}
    for candidate in registry.candidates:
        if candidate.id not in selected_ids:
            sections[candidate.section].append(candidate.finding)
            supplemented[candidate.section] = None
    sections["data_limitations"] = list(registry.data_limitations)
    brief = FinancialBrief(executive_summary=registry.executive_summary, **sections)
    return brief, BriefCoverage(available_candidates=len(registry.candidates), selected_candidates=len(selected),
                                supplemented_sections=list(supplemented))
