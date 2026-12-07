"""Deterministic claims and bounded interpretation choices for the analyst brief."""

import re
from decimal import Decimal
from math import isfinite

from .analysis import RECEIVABLES_COMPARISON_VERSION
from .brief_contracts import EvidenceTrend

TREND_METRICS = {"CFO", "PAT", "CASH", "WC"}
TREND_INTENTS = {"up", "down", "flat"}
THRESHOLD_INTENTS = {"above", "below", "equal"}
INTENTS = (
    "review", "up", "down", "flat", "above", "below", "equal", "unavailable", "favourable_context",
    "sales_context", "receivables_context", "accrual_context", "cash_reconciliation", "distress_context",
    "billing_hypothesis", "timing_hypothesis", "receivables_growth_gap",
)


def metric_id(id_):
    return re.sub(r"^FY[0-9]{4}\.", "", id_)


def concern_anchor(fact):
    return fact.status in {"flagged", "warning"} or (
        fact.status == "observation" and metric_id(fact.id) in {"CFO", "PAT"}
        and fact.value is not None and fact.value < 0)


def comparable_receivables_lead(fact):
    lead = fact.receivables_lead
    return (lead is not None and lead.methodology_id == RECEIVABLES_COMPARISON_VERSION and fact.year is not None
            and lead.prior_year == fact.year - 1 and fact.id == f"FY{fact.year}.REC"
            and fact.unit == "percentage_points" and fact.status in {"observation", "flagged"}
            and fact.value is not None and fact.value > 0 and fact.value == lead.receivables_growth - lead.revenue_growth)


def threshold_relation(fact):
    if (fact.value is None or fact.review_threshold is None or fact.review_operator is None
            or not isfinite(fact.value) or not isfinite(fact.review_threshold)):
        return None
    return "above" if fact.value > fact.review_threshold else "below" if fact.value < fact.review_threshold else "equal"


def sign(value):
    return "-" if value < 0 else "+" if value > 0 else "0"


def finite_float(value):
    result = float(value)
    return result if isfinite(result) else None


def evidence_trends(facts, periods):
    by_id = {fact.id: fact for fact in facts}
    trends = []
    for period in periods:
        current_year, previous_year = period["year"], period["prior_year"]
        for metric in sorted(TREND_METRICS):
            current = by_id.get(f"FY{current_year}.{metric}")
            previous = by_id.get(f"FY{previous_year}.{metric}")
            if not previous or not current:
                continue
            trend = dict(previous_id=previous.id, current_id=current.id, change=None, change_pct=None, signs=None)
            if (previous.value is None or current.value is None or previous.unit != current.unit
                    or not isfinite(previous.value) or not isfinite(current.value)):
                trends.append(EvidenceTrend(**trend, direction="unavailable", limitation="missing_or_incompatible_values"))
                continue
            p, c = Decimal(str(previous.value)), Decimal(str(current.value))
            difference = c - p
            trend.update(change=finite_float(difference), signs=sign(p) + sign(c))
            if p > 0 and c >= 0:
                trend["change_pct"] = finite_float(difference / p * 100)
            limitation = ("non_finite_change" if trend["change"] is None else
                          "percentage_requires_positive_base_and_nonnegative_end" if p <= 0 or c < 0 else
                          "non_finite_percentage" if trend["change_pct"] is None else None)
            direction = "up" if c > p else "down" if c < p else "flat"
            trends.append(EvidenceTrend(**trend, direction=direction, limitation=limitation))
    return trends


class ClaimError(ValueError):
    def __init__(self, rule, required):
        self.rule = rule
        self.required = required


def fact_name(fact):
    return f"FY{fact.year} {fact.label}" if fact.year is not None else fact.label


def display_number(value, unit, currency, *, exact=False):
    val = Decimal(str(value)) * (100 if unit in {"percent", "percentage_points"} else 1)
    suffix = {"percent": "%", "percentage_points": " pp", "multiple": "×", "crores": f" crore {currency}"}.get(
        unit, f" {unit}" if unit else "")
    if val and abs(val.adjusted()) > 12:
        return (f"{val.normalize():E}" if exact else f"{val:.4E}") + suffix
    number = f"{val:,f}" if exact else f"{val:,.2f}" if unit == "crores" else f"{val:,.4f}"
    if val and not any(character in "123456789" for character in number):
        number = f"{val:,f}"
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return number + suffix


def display_comparison(left, right, unit, currency):
    shown = [display_number(value, unit, currency) for value in (left, right)]
    if left != right and shown[0] == shown[1]:
        return [display_number(value, unit, currency, exact=True) for value in (left, right)]
    return shown


INTERPRETATIONS = {
    "sales_context": ({"BENEISH.SGI", "SALES_GROWTH"},
                      "Check volume, pricing and business mix. Revenue growth alone does not indicate aggressive accounting."),
    "receivables_context": ({"BENEISH.DSRI", "REC", "REC_GROWTH"},
                             "Review collection timing, terms and receivables ageing. This indicator alone cannot establish sales overstatement."),
    "accrual_context": ({"BENEISH.TATA", "ACC"},
                         "Reconcile accruals with operating cash flow and non-cash items. This indicator is a screening signal."),
    "cash_reconciliation": ({"CASH", "CFO", "PAT", "WC"},
                              "Review the reconciliation between profit, operating cash flow and working capital movements."),
    "distress_context": ({"ALTMAN"},
                          "The score screens for financial distress. Verify the model's applicability and the issuer's funding disclosures."),
    "billing_hypothesis": ({"BENEISH.DSRI", "REC", "REC_GROWTH"},
                            "Hypothesis to test: billing or collection timing could contribute to the reported receivables pattern. Check ageing, credit terms and subsequent receipts for supporting or contrary evidence."),
    "timing_hypothesis": ({"BENEISH.TATA", "ACC", "CASH", "CFO", "PAT", "WC"},
                           "Hypothesis to test: working capital timing or non-cash items could affect cash conversion. Check the operating cash flow reconciliation for supporting or contrary evidence."),
}


def render_claim(intent, facts, evidence, section):
    if intent not in INTENTS:
        raise ClaimError("unsupported_intent", "Select an approved claim or investigation intent from the instructions. Free-text claims are not accepted.")
    if section == "favourable_observations" and intent != "favourable_context":
        raise ClaimError("incompatible_evidence", "Use favourable_context with an explicit favourable observation, or leave this section empty.")
    if section == "alternative_explanations" and intent not in {"billing_hypothesis", "timing_hypothesis"}:
        raise ClaimError("incompatible_evidence", "Select a supported hypothesis or leave this section empty.")
    if section == "data_limitations" and intent != "unavailable":
        raise ClaimError("incompatible_evidence", "Use unavailable with a cited limitation or leave this section empty.")
    if section == "financial_distress" and (intent != "distress_context" or not any(metric_id(fact.id) == "ALTMAN" for fact in facts)):
        raise ClaimError("incompatible_evidence", "Use distress_context with a measured Altman score. Discuss missing model inputs under data limitations.")
    if intent == "receivables_growth_gap":
        if (section != "investigation_questions" or len(facts) != 1 or facts[0].year not in evidence.years
                or not comparable_receivables_lead(facts[0])):
            raise ClaimError("incompatible_evidence", "This investigation requires one comparable positive net receivables growth gap.")
        fact = facts[0]
        gap = display_number(fact.value, fact.unit, evidence.currency)
        return (f"Compared with FY{fact.receivables_lead.prior_year}, the FY{fact.year} net trade receivables growth rate "
                f"was {gap} above net operating revenue growth. Check billing timing, credit terms, receivables ageing and subsequent "
                "collections for evidence that could explain or challenge the pattern. The gap alone cannot establish a collection problem or misstatement.")
    ids = {fact.id for fact in facts}
    if intent in TREND_INTENTS:
        trend = next((item for item in (evidence.trends or []) if {item.previous_id, item.current_id} == ids), None)
        if not trend or trend.direction == "unavailable":
            raise ClaimError("unavailable_trend", "Cite two available readings of the same metric from a supplied comparable trend.")
        if trend.direction != intent:
            raise ClaimError("trend_mismatch", f"The deterministic direction is {trend.direction}. See the two cited FY values.")
        previous, current = sorted(facts, key=lambda fact: fact.year)
        old, new = display_comparison(previous.value, current.value, current.unit, evidence.currency)
        movement = {"up": "increased", "down": "decreased", "flat": "was unchanged"}[intent]
        return f"{current.label} {movement} from {old} in FY{previous.year} to {new} in FY{current.year}."
    if intent in THRESHOLD_INTENTS:
        fact = facts[0]
        relation = threshold_relation(fact)
        if len(facts) != 1 or relation is None:
            raise ClaimError("incompatible_evidence", "Cite one measured metric with an applicable review threshold.")
        if relation != intent:
            raise ClaimError("threshold_mismatch", f"The value is {relation} relative to the configured threshold. Compare unrounded values.")
        value, threshold = display_comparison(fact.value, fact.review_threshold, fact.unit, evidence.currency)
        flag = "The engine flagged this result for review." if fact.status == "flagged" else "The engine did not flag this result for review."
        comparison = "equal to" if intent == "equal" else intent
        return (f"{fact_name(fact)} was {value}, {comparison} the {threshold} cutoff. The review rule is "
                f"{fact.review_operator} {threshold}. {flag} A screening result needs corroborating evidence.")

    if intent == "unavailable" and any(fact.status == "unavailable" for fact in facts):
        names = "; ".join(fact_name(fact) for fact in facts if fact.status == "unavailable")
        return f"Unavailable for this scope: {names}. Inspect the cited evidence for the input or applicability limitation."
    if intent == "favourable_context" and any(fact.status == "favourable" for fact in facts):
        return " ".join(f"{fact_name(fact)}. {fact.note or 'Review the circumstances before drawing a conclusion.'}"
                        for fact in facts if fact.status == "favourable")
    if intent == "review":
        names = "; ".join(fact_name(fact) for fact in facts)
        return f"Review the underlying disclosures for {names}. Inspect the cited results and any input limitations."
    if intent in INTERPRETATIONS:
        compatible, text = INTERPRETATIONS[intent]
        if any(metric_id(fact.id) in compatible and fact.value is not None for fact in facts):
            return text
    raise ClaimError("incompatible_evidence", "Use a claim supported by the metric and availability of the cited evidence, or leave the section empty.")
