from decimal import Decimal, ROUND_HALF_UP, localcontext
from calendar import monthrange
from enum import StrEnum
from math import isfinite, log10
from collections import Counter, defaultdict
import re

import numpy as np
from scipy.stats import multinomial

from .models import FIELDS, MERGED_VINTAGE_WARNING, UNITS, WORKBOOK_VINTAGE_WARNING, CompanyCase, DigitSample, non_finite_amount, same_amount

COEFFICIENTS = {"DSRI": .920, "GMI": .528, "AQI": .404, "SGI": .892,
                "DEPI": .115, "SGAI": -.172, "LVGI": -.327, "TATA": 4.697}
INTERCEPT = -4.840
M_THRESHOLD = -1.78
ALPHA = .05
TRIALS = 30000
SEED = 1729
FINANCIAL_METHOD_VERSION = "fal-1"
BENFORD_METHOD_VERSION = "discrete-ks-1"
DATED_PERIOD_POLICY_VERSION = "dated-period-1"
RECEIVABLES_COMPARISON_VERSION = "receivables-growth-gap-1"
RECEIVABLES_COMPARISON_FORMULA = "(Net trade receivables t ÷ t−1 − 1) − (Net operating revenue t ÷ t−1 − 1)"
MIXED_VINTAGE_WARNINGS = {WORKBOOK_VINTAGE_WARNING, MERGED_VINTAGE_WARNING}
INCOMPATIBLE_RECEIVABLES_LABEL = re.compile(r"\b(?:gross|overdue|past[ -]due|ageing|aging|aged|unbilled|contract assets?)\b", re.I)
DIGITS = np.arange(1, 10)
BENFORD_P = np.log10(1 + 1 / DIGITS)
FAL_P = np.array([.301, .176, .125, .097, .079, .067, .058, .051, .046])
INDEX_FIELDS = {
    "DSRI": ("receivables", "revenue"),
    "GMI": ("cost_of_sales", "revenue"),
    "AQI": ("current_assets", "ppe", "cwip", "noncurrent_investments", "total_assets"),
    "SGI": ("revenue",),
    "DEPI": ("depreciation", "ppe", "intangibles"),
    "SGAI": ("sga", "revenue"),
    "LVGI": ("current_liabilities", "long_term_debt", "total_assets"),
    "TATA": ("continuing_profit", "operating_cash_flow", "total_assets"),
}
INDEX_BASES = {
    "DSRI": "Both revenue values and the prior receivables-to-revenue ratio must be positive.",
    "GMI": "Current and prior gross margins must be positive.",
    "AQI": "Total assets must be positive, summed asset components must not exceed total assets, and the prior residual share must be positive.",
    "SGI": "Prior net operating revenue must be positive.",
    "DEPI": "Both depreciable bases and the current depreciation rate must be positive.",
    "SGAI": "Both revenue values and the prior SG&A-to-revenue ratio must be positive.",
    "LVGI": "Both total asset values and the prior leverage ratio must be positive.",
    "TATA": "Closing total assets must be positive.",
}
REVIEW_FIELDS = {
    "CASH": (("operating_cash_flow", "profit"), (), "CFO/PAT requires positive reported profit."),
    "REC": (("receivables", "revenue"), ("receivables", "revenue"), "Both prior receivables and prior net revenue must be positive."),
    "INV": (("inventory", "cost_of_sales"), ("inventory", "cost_of_sales"), "Both prior inventory and prior cost of sales must be positive."),
    "ACC": (("profit", "operating_cash_flow", "total_assets"), ("total_assets",), "Both asset values must be positive to compute average assets."),
    "LEV": (("debt", "total_assets"), (), "Closing total assets must be positive."),
}

INDEX_RULES = {
    "DSRI": ("Days sales in receivables", "(Receivables / net operating revenue) t ÷ t−1", "above", 1,
             "Review credit terms, receivables ageing and post-year-end collections."),
    "GMI": ("Gross margin", "Gross margin t−1 ÷ t, using cost of sales including D&A", "above", 1,
            "Review whether gross margins compressed and whether production costs were classified consistently."),
    "AQI": ("Asset quality", "Residual asset share t ÷ t−1. Share = 1 − (current assets + tangible PPE + CWIP + non-current investments) / total assets", "above", 1,
            "Inspect movements in deferred and other long-term assets and the basis for capitalisation."),
    "SGI": ("Sales growth", "Net operating revenue t ÷ t−1", "above", 1,
            "Check whether volume, pricing and acquisitions reconcile to reported growth."),
    "DEPI": ("Depreciation", "Depreciation rate t−1 ÷ t. Rate = D&A / (tangible PPE + intangibles + D&A)", "above", 1,
             "Review useful lives, depreciation methods and changes in the asset mix."),
    "SGAI": ("SG&A expense", "(SG&A / net operating revenue) t ÷ t−1", "below", 1,
             "Review operating leverage and expense reclassification. The coursework maps SG&A to other expenses."),
    "LVGI": ("Beneish leverage", "[(Current liabilities + long-term borrowings) / total assets] t ÷ t−1", "below", 1,
             "Check financing and liability reclassifications. The coursework uses a negative coefficient."),
    "TATA": ("Total accruals to total assets", "(Profit from continuing operations − CFO) / closing total assets", "above", 0,
             "Review material non-cash income and the sources of timing differences.")
}
SIGNAL_RULES = {
    "CASH": ("CFO / PAT", "Operating cash flow ÷ reported profit after tax", "below", .70, 3,
             "Reconcile profit with operating cash flow and inspect working-capital movements."),
    "REC": ("Receivables growth gap", "Receivables growth minus net operating revenue growth", "above", .15, 3,
            "Review ageing, changes in credit terms and subsequent cash collections."),
    "INV": ("Inventory growth gap", "Inventory growth minus cost-of-sales growth", "above", .15, 2,
            "Review slow-moving stock, write-downs, seasonality and production build-up."),
    "ACC": ("Accruals on average assets", "(Reported PAT − CFO) ÷ average opening and closing total assets", "above", .08, 3,
            "Review cash-flow reconciliation and non-cash estimates. This denominator differs from Beneish TATA."),
    "LEV": ("Debt to assets", "Interest-bearing debt ÷ closing total assets", "above", .55, 1,
            "Inspect borrowing maturity and use sector context when assessing leverage.")
}
SUPPLEMENTARY = {
    "WC": ("Working capital", "Closing current assets − closing current liabilities", None, None,
           "Track the net short-term operating balance and review the underlying current accounts.", "crores"),
    "FAL_CFO": ("Coursework cash conversion", "Operating cash flow ÷ reported PAT", "below", 1,
                "Coursework notes treat CFO/PAT below 1 as a negative cash-conversion signal.", "multiple"),
    "A2_CFO": ("Assignment 2 CFO / computed PAT", "CFO ÷ [computed PBT × (1 − tax expense / reported PBT)]", None, None,
               "Assignment 2 uses a computed tax-adjusted operating profit base. Compare it with reported CFO/PAT.", "multiple"),
    "CFO_DEBT": ("CFO to total debt", "Operating cash flow ÷ interest-bearing debt", None, None,
                 "Review cash available in relation to outstanding borrowings.", "multiple"),
    "CFO_LTB": ("CFO to long-term borrowings", "Operating cash flow ÷ closing long-term borrowings", None, None,
                "Read this coverage measure alongside short-term debt and other financing obligations.", "multiple"),
    "CFO_CL": ("CFO to current liabilities", "Operating cash flow ÷ closing current liabilities", None, None,
               "Review cash generation relative to obligations due within one year.", "multiple"),
    "CFO_CAPEX": ("CFO to estimated gross CapEx", "CFO ÷ [change in (tangible PPE + intangibles + CWIP) + current D&A]", None, None,
                  "This coursework proxy can also reflect acquisitions or disposals. Check the cash-flow statement.", "multiple"),
    "DR": ("Days receivables", "Closing trade receivables ÷ net operating revenue × 365", None, None,
           "Compare collections within the same industry.", "days"),
    "DI": ("Days inventory", "Closing inventory ÷ cost of sales including D&A × 365", None, None,
           "Compare turnover with peers and the company’s own operating cycle.", "days"),
    "DP": ("Days payables", "Closing trade payables ÷ cost of sales including D&A × 365", None, None,
           "Check payment terms and whether longer settlement reflects normal operations.", "days"),
    "CCC": ("Cash conversion cycle", "Days receivables + days inventory − days payables", None, None,
            "A negative cycle means collections and stock turnover precede supplier payments under this approximation.", "days"),
    "SALES_GROWTH": ("Revenue growth", "Net operating revenue t ÷ t−1 minus 1", None, None,
                     "Read against the receivables trend.", "percent"),
    "REC_GROWTH": ("Receivables growth", "Trade receivables t ÷ t−1 minus 1", None, None,
                   "Compare receivables growth with operating revenue growth.", "percent"),
    "INV_GROWTH": ("Inventory growth", "Inventory t ÷ t−1 minus 1", None, None,
                   "Compare with production and cost-of-sales growth.", "percent"),
    "COGS_GROWTH": ("Cost-of-sales growth", "Cost of sales including D&A t ÷ t−1 minus 1", None, None,
                    "Use the same cost basis in both years.", "percent"),
    "GPBDA": ("Gross margin before D&A", "(Net operating revenue − (cost of sales including D&A − D&A)) ÷ net operating revenue", None, None,
             "Assignment 1 excludes D&A. Beneish GMI uses gross margin after D&A.", "percent"),
    "DE": ("Debt to equity", "Short-term plus long-term borrowings ÷ total equity, including NCI", None, None,
           "Compare with financing structure and covenant definitions.", "multiple"),
    "DOL": ("Degree of operating leverage", "Change in computed EBIT ÷ change in net operating revenue. EBIT = revenue − total expenses + finance costs", None, None,
            "A small revenue-growth denominator makes this ratio sensitive.", "multiple"),
    "DFL": ("Degree of financial leverage", "Change in computed PBT ÷ change in computed EBIT. PBT = revenue − total expenses", None, None,
            "Compare with interest costs and inspect near-zero bases.", "multiple"),
    "DCL": ("Degree of combined leverage", "Change in computed PBT ÷ change in net operating revenue", None, None,
            "Review the sensitivity of financing and operating costs together.", "multiple")
}


class Issue(StrEnum):
    MISSING_INPUTS = "missing_inputs"
    ZERO_DENOMINATOR = "zero_denominator"
    INDETERMINATE = "indeterminate"
    NEGATIVE_DENOMINATOR = "negative_denominator"
    NON_FINITE = "non_finite"
    NUMERICAL_UNDERFLOW = "numerical_underflow"
    INVALID_INPUT = "invalid_input"
    MISSING_FORMULA_CACHE = "missing_formula_cache"
    INCOMPATIBLE_PERIODS = "incompatible_periods"
    NOT_APPLICABLE = "not_applicable"
    MODEL_NOT_CONFIGURED = "model_not_configured"
    INCOMPLETE_COMPONENTS = "incomplete_components"
    UNSUITABLE_SAMPLE = "unsuitable_sample"
    NO_OBSERVATIONS = "no_observations"


MESSAGES = {
    Issue.MISSING_INPUTS: "Insufficient financial inputs.",
    Issue.ZERO_DENOMINATOR: "Undefined — zero denominator.",
    Issue.INDETERMINATE: "Indeterminate — 0/0.",
    Issue.NEGATIVE_DENOMINATOR: "Invalid negative denominator.",
    Issue.NON_FINITE: "Non-finite result or input. Check for NaN, infinity or numerical overflow.",
    Issue.NUMERICAL_UNDERFLOW: "The nonzero result is too small to represent.",
    Issue.INVALID_INPUT: "An input is outside the financial model's calculation rules.",
    Issue.MISSING_FORMULA_CACHE: "Excel formula has no cached result. Recalculate and save the source workbook, or provide a reviewed amount.",
    Issue.INCOMPATIBLE_PERIODS: "Incompatible financial periods. A comparable immediately preceding fiscal year is required.",
    Issue.NOT_APPLICABLE: "Not applicable.",
    Issue.MODEL_NOT_CONFIGURED: "Confirm the company type and select an applicable model.",
    Issue.INCOMPLETE_COMPONENTS: "A complete score requires every component. Review the unavailable components.",
    Issue.UNSUITABLE_SAMPLE: "This sample does not support statistical inference.",
    Issue.NO_OBSERVATIONS: "The sample has no usable non-zero observations.",
}


def issue_for(*values):
    issue = None
    for value in values:
        if isinstance(value, Issue):
            current = value
        elif value is None:
            current = Issue.MISSING_INPUTS
        else:
            try:
                current = None if isfinite(value) else Issue.NON_FINITE
            except OverflowError:
                current = Issue.NON_FINITE
        if current == Issue.NON_FINITE:
            return current
        if issue in (None, Issue.MISSING_INPUTS) and current is not None:
            issue = current
    return issue


def numeric(value):
    return None if issue_for(value) else value


def checked(value):
    return issue_for(value) or value


def combine(*values):
    issue = issue_for(*values)
    if issue:
        return issue
    total = sum(values)
    if isfinite(total):
        return total
    # A wide intermediate sum can overflow even when offsetting terms leave a finite total.
    with localcontext() as context:
        context.prec = 1100
        return checked(float(sum(Decimal.from_float(float(value)) for value in values)))


def multiply(left, right):
    issue = issue_for(left, right)
    if issue:
        return issue
    value = left * right
    return Issue.NUMERICAL_UNDERFLOW if value == 0 and left != 0 and right != 0 else checked(value)


def negate(value):
    return issue_for(value) or -value


def ratio(numerator, denominator, signed=False):
    issue = issue_for(numerator, denominator)
    if issue:
        return issue
    if denominator == 0:
        return Issue.INDETERMINATE if numerator == 0 else Issue.ZERO_DENOMINATOR
    if not signed and denominator < 0:
        return Issue.NEGATIVE_DENOMINATOR
    value = numerator / denominator
    return Issue.NUMERICAL_UNDERFLOW if value == 0 and numerator != 0 else checked(value)


def growth(current, previous, signed=False):
    return combine(ratio(current, previous, signed), -1)


def metrics(row):
    if row is None:
        return {}
    a = row.amounts.copy()
    for field in FIELDS:
        trace = row.provenance.get(field)
        if a.get(field) is None:
            if field in row.amount_issues:
                a[field] = Issue(row.amount_issues[field])
            elif trace and non_finite_amount(trace.raw_value):
                a[field] = Issue.NON_FINITE
    a["cost_of_sales"] = a.get("cost_of_sales")
    if a["cost_of_sales"] is None:
        a["cost_of_sales"] = combine(a.get("total_expenses"), negate(a.get("finance_cost")), negate(a.get("sga")))
    if not issue_for(a["cost_of_sales"]) and a["cost_of_sales"] < 0:
        a["cost_of_sales"] = Issue.INVALID_INPUT
    if a.get("debt") is None:
        a["debt"] = combine(a.get("long_term_debt"), a.get("short_term_debt"))
    if a.get("equity") is None:
        a["equity"] = (a.get("owners_equity") if row.basis == "Standalone" else
                       combine(a.get("owners_equity"), a.get("minority_interest")))
    if a.get("total_liabilities") is None:
        a["total_liabilities"] = combine(a.get("current_liabilities"), a.get("noncurrent_liabilities"))
    get = a.get
    sales, assets, dep = get("revenue"), get("total_assets"), get("depreciation")
    residual = ratio(combine(get("current_assets"), get("ppe"), get("cwip"), get("noncurrent_investments")), assets)
    return {
        **a, "rec_share": ratio(get("receivables"), sales),
        "margin": ratio(combine(sales, negate(get("cost_of_sales"))), sales),
        "residual": issue_for(residual) or (1 - residual if residual <= 1 else Issue.INVALID_INPUT),
        "dep_rate": ratio(dep, combine(get("ppe"), get("intangibles"), dep)),
        "sga_share": ratio(get("sga"), sales),
        "lev_share": ratio(combine(get("current_liabilities"), get("long_term_debt")), assets),
        "tata": ratio(combine(get("continuing_profit"), negate(get("operating_cash_flow"))), assets),
        "cash": ratio(get("operating_cash_flow"), get("profit")),
        "ebit": combine(sales, negate(get("total_expenses")), get("finance_cost")),
        "pbt": combine(sales, negate(get("total_expenses"))),
        "working_capital": combine(get("current_assets"), negate(get("current_liabilities"))),
        "net_capex_base": combine(get("ppe"), get("intangibles"), get("cwip")),
    }


def financial_inputs(row, values, fields):
    derivations = {
        "cost_of_sales": ("Total expenses − finance costs − coursework SG&A", ("total_expenses", "finance_cost", "sga")),
        "debt": ("Long-term borrowings + short-term borrowings", ("long_term_debt", "short_term_debt")),
        "equity": ("Standalone owners’ equity", ("owners_equity",)) if row.basis == "Standalone" else
                  ("Owners’ equity + non-controlling interest", ("owners_equity", "minority_interest")),
        "total_liabilities": ("Current liabilities + non-current liabilities", ("current_liabilities", "noncurrent_liabilities")),
        "ebit": ("Net operating revenue − total expenses + finance costs", ("revenue", "total_expenses", "finance_cost")),
        "pbt": ("Net operating revenue − total expenses", ("revenue", "total_expenses")),
        "working_capital": ("Current assets − current liabilities", ("current_assets", "current_liabilities")),
    }
    labels = {**FIELDS, "ebit": "Coursework computed EBIT", "pbt": "Coursework computed PBT", "working_capital": "Working capital"}
    result = []
    for key in fields:
        raw = values.get(key)
        value = numeric(raw)
        issue = issue_for(raw)
        formula, dependencies = derivations.get(key, (None, ()))
        derived = row.amounts.get(key) is None and formula and not (
            key in row.amount_issues or key in row.provenance and non_finite_amount(row.provenance[key].raw_value))
        entry = {"field": key, "label": labels[key], "year": row.fiscal_year, "value": value, "filing": row.source,
                 "status": "missing" if value is None else "derived" if derived else "available",
                 "reason_code": issue, "reason": MESSAGES.get(issue),
                 "formula": formula if derived else None,
                 "sources": [], "missing_dependencies": [labels[dep] for dep in dependencies
                    if issue_for(values.get(dep)) == Issue.MISSING_INPUTS] if value is None else []}
        for field in (dependencies if entry["formula"] else (key,)):
            if field in row.provenance:
                entry["sources"].append(row.provenance[field].model_dump())
        result.append(entry)
    return result


ALTMAN_MODELS = {
    "fal": ("FAL classroom Altman", "public_manufacturing", (1.2, 1.4, 3.3, .6, .999), 1.81, 2.91),
    "original": ("Altman 1968 · public manufacturing", "public_manufacturing", (1.2, 1.4, 3.3, .6, .999), 1.81, 2.99),
    "nonmanufacturing": ("Altman Z″ · nonfinancial non-manufacturing", "nonfinancial_nonmanufacturing",
                         (6.56, 3.26, 6.72, 1.05), 1.10, None),
}


def altman(case, row, values):
    model = ALTMAN_MODELS.get(case.altman_variant)
    result = {"variant": case.altman_variant, "model": model[0] if model else None,
              "applicability": model[1] if model else None, "status": "not_configured", "score": None,
              "zone": None, "distress": model[3] if model else None, "safe": model[4] if model else None,
              "components": [], "reason": MESSAGES[Issue.MODEL_NOT_CONFIGURED], "reason_code": Issue.MODEL_NOT_CONFIGURED,
              "market_equity": row.market_equity.model_dump(mode="json") if row.market_equity and numeric(row.market_equity.value) is not None else None}
    if excluded_financial(case):
        return {**result, "status": "not_applicable", "reason_code": Issue.NOT_APPLICABLE,
                "reason": "Not applicable. These Altman variants exclude financial institutions."}
    if not model:
        return result
    if case.company_type != model[1] or (model[1] == "public_manufacturing" and case.universe != "Listed"):
        return {**result, "status": "not_applicable", "reason_code": Issue.NOT_APPLICABLE,
                "reason": "Not applicable. The selected variant does not match the confirmed issuer type or listing status."}
    get = values.get
    assets = get("total_assets")
    fal, nonmanufacturing = case.altman_variant == "fal", case.altman_variant == "nonmanufacturing"
    ebit = get("ebit") if fal else get("reported_ebit")
    ebit_fields = ("ebit",) if fal else ("reported_ebit",) if ebit is not None else ("reported_pbt", "finance_cost")
    ebit_label = "Coursework computed EBIT" if fal else "Reported EBIT" if ebit is not None else "Reported PBT + finance costs"
    if not fal and ebit is None:
        ebit = combine(get("reported_pbt"), get("finance_cost"))
    debt = "debt" if fal else "total_liabilities"
    equity = get("equity") if nonmanufacturing else row.market_equity.value if row.market_equity else None
    equity_label = "Book equity" if nonmanufacturing else "Market equity"
    entries = [
        ("Working capital / assets", "(Current assets − current liabilities) / total assets",
         ratio(combine(get("current_assets"), negate(get("current_liabilities"))), assets), ("current_assets", "current_liabilities", "total_assets")),
        ("Retained earnings / assets", "Reported retained earnings / total assets",
         ratio(get("retained_earnings"), assets), ("retained_earnings", "total_assets")),
        ("EBIT / assets", f"({ebit_label}) / total assets", ratio(ebit, assets), (*ebit_fields, "total_assets")),
        (f"{equity_label} / obligations", f"{equity_label} / {'interest-bearing debt' if fal else 'total liabilities'}",
         ratio(equity, get(debt)), ("equity", debt) if nonmanufacturing else (debt,)),
    ]
    if not nonmanufacturing:
        entries.append(("Sales / assets", "Net operating revenue / total assets", ratio(get("revenue"), assets), ("revenue", "total_assets")))
    contributions = []
    for index, (label, formula, value, fields) in enumerate(entries):
        coefficient = model[2][index]
        contribution = multiply(coefficient, value)
        contributions.append(contribution)
        inputs = financial_inputs(row, values, fields)
        if index == 3 and not nonmanufacturing:
            market = result["market_equity"]
            inputs.append({"field": "market_equity", "label": "Market equity at fiscal close", "year": row.fiscal_year,
                           "value": numeric(equity), "status": "available" if market else "missing",
                           "reason_code": issue_for(equity), "reason": MESSAGES.get(issue_for(equity)),
                           "filing": f"{market['source']} · as of {market['as_of']}" if market else None,
                           "formula": None, "sources": [], "missing_dependencies": []})
        missing = [item["label"] for item in inputs if item["status"] == "missing"]
        result["components"].append(observation(f"X{index + 1}", label, formula, None, None,
                                                "Review the financial inputs and fiscal scope.", value, "multiple",
                                                coefficient=coefficient, contribution=numeric(contribution),
                                                contribution_reason_code=issue_for(contribution),
                                                inputs=inputs))
        if issue_for(value) == Issue.MISSING_INPUTS and missing:
            result["components"][-1]["unavailable_reason"] += " Missing: " + ", ".join(missing)
    total = combine(*contributions)
    score = numeric(total)
    if score is None:
        return {**result, "status": "insufficient_inputs", **composite_issue(total)}
    zone = ("Distress" if score < model[3] else "Above distress cutoff" if model[4] is None else
            "Safe" if score > model[4] else "Grey")
    return {**result, "status": "calculated", "reason": None, "reason_code": None, "score": score, "zone": zone}


def excluded_financial(case):
    words = set(re.findall(r"[a-z]+", case.sector.lower()))
    return case.company_type == "financial" or bool(words & {"banks", "bank", "banking", "nbfcs", "nbfc", "insurance", "insurer"}) or (
        "financial" in words and bool(words & {"services", "institutions", "institution"}))


def financial_interpretations(row, current, previous, case):
    findings = []

    def add(code, tone, title, message, *related_metrics):
        findings.append({"code": code, "tone": tone, "title": title, "message": message,
                         "related_metrics": list(related_metrics)})

    def get(field):
        return numeric(current.get(field))

    def prior(field):
        return numeric(previous.get(field))

    financial = case is not None and excluded_financial(case)
    sector = case.sector.lower() if case else ""
    stock_business = (case is not None and case.company_type == "public_manufacturing") or bool(
        re.search(r"\b(manufactur\w*|retail\w*|wholesale\w*|fmcg|distribut\w*)\b", sector))
    service_business = bool(re.search(r"\b(software|saas|it services|consulting|professional services)\b", sector))
    debt, long_term, short_term = (get(field) for field in ("debt", "long_term_debt", "short_term_debt"))
    finance, cfo, equity, working_capital = (get(field) for field in ("finance_cost", "operating_cash_flow", "equity", "working_capital"))
    liquidity_pressure = any(value is not None and value < 0 for value in (cfo, working_capital, equity))
    positive_borrowings = any(value is not None and value > 0 for value in (debt, long_term, short_term))
    conflicting_debt = debt == 0 and positive_borrowings
    funding_note = " Review sector funding and regulatory capital disclosures." if financial else ""

    if long_term == 0:
        if conflicting_debt:
            tone, context = "review", " A borrowing line conflicts with the zero total. Reconcile the funding disclosures."
        elif short_term is not None and short_term > 0:
            tone, context = "context", " Short-term borrowings are positive. Review near-term maturities and liquidity."
        elif financial or liquidity_pressure or positive_borrowings or (finance is not None and finance > 0):
            tone, context = "context", " Review total funding, financing costs and liquidity alongside the zero balance."
        else:
            tone, context = "potentially_favourable", " This can reduce long-term borrowing exposure. Check other funding and lease obligations."
        add("zero_long_term_borrowings", tone, "Long-term borrowings reported as zero",
            "CFO coverage of long-term borrowings has no positive borrowing base." + context + funding_note, "CFO_LTB")

    if debt == 0:
        source = ("Total interest-bearing debt is reported as zero." if row.amounts.get("debt") is not None else
                  "Total interest-bearing debt is zero based on the reported short- and long-term amounts.")
        if conflicting_debt:
            tone, context = "review", " A positive borrowing line conflicts with the reported total. Reconcile both disclosures."
        elif financial or liquidity_pressure or (finance is not None and finance > 0):
            tone, context = "context", " Review finance costs, liquidity and other funding obligations before interpreting the zero balance."
        else:
            tone, context = "potentially_favourable", " This can indicate lower borrowing exposure. Check leases and other commitments."
        add("zero_total_debt", tone, "Zero interest-bearing debt", source + context + funding_note, "CFO_DEBT", "LEV", "DE")

    if finance == 0:
        tone = "review" if positive_borrowings else "context"
        context = (" Borrowings are positive in the current period. Reconcile balance dates, capitalised interest and expense classification."
                   if positive_borrowings else " Check the finance cost and lease notes for the scope of the disclosure.")
        add("zero_finance_cost", tone, "Finance costs reported as zero",
            "The mapped finance-cost line shows zero." + context + funding_note)

    inventory, revenue, profit = (get(field) for field in ("inventory", "revenue", "profit"))
    previous_inventory, previous_revenue = prior("inventory"), prior("revenue")
    if inventory == 0:
        if stock_business and not financial:
            tone, context = "review", " Reconcile the year-end balance with the stock-dependent business, seasonality and inventory notes."
        elif previous_inventory is not None and previous_inventory > 0:
            tone, context = "review", " The comparable prior period held inventory. Check disposals, reclassification and changes in operations."
        elif service_business or financial:
            tone, context = "context", " A service or financial business can operate with little inventory. Check the actual business mix."
        else:
            tone, context = "context", " Assess whether the operating model normally holds stock."
        add("zero_inventory", tone, "Inventory reported as zero", "The closing inventory balance is zero." + context,
            "DI", "INV_GROWTH", "INV")
    elif previous_inventory == 0 and inventory is not None and inventory > 0:
        add("zero_prior_inventory", "context", "Inventory reported after a zero base",
            "Inventory is now positive. The comparable prior balance was zero, so percentage growth has no positive base.", "INV_GROWTH", "INV")

    if revenue == 0:
        if previous_revenue is not None and previous_revenue > 0:
            context = " The comparable prior period reported revenue. Check business continuity, scope and revenue classification."
        elif financial:
            context = " Check whether the mapped revenue line captures the operating income reported by the financial business."
        else:
            context = " Check whether operations had begun and whether the mapped revenue line covers the issuer's activities."
        add("zero_revenue", "review", "Net operating revenue reported as zero", "The selected fiscal year shows zero operating revenue." +
            context, "SALES_GROWTH", "SGI", "DR")
    elif previous_revenue == 0 and revenue is not None and revenue > 0:
        add("zero_prior_revenue", "context", "Revenue reported after a zero base",
            "Operating revenue is now positive. The comparable prior figure was zero, so percentage growth has no positive base.",
            "SALES_GROWTH", "SGI")

    if profit == 0:
        if cfo is None:
            context = " Operating cash flow is unavailable."
        elif cfo < 0:
            context = " Operating cash outflow warrants a cash-flow and working-capital review."
        elif cfo > 0:
            context = " Positive operating cash flow is a separate observation. Review the cash-to-earnings reconciliation."
        else:
            context = " Operating cash flow is also zero. Review the cash-flow statement and operating activity."
        add("zero_pat", "review" if cfo is not None and cfo < 0 else "context", "PAT reported as zero",
            "Reported earnings are at break-even." + context, "CASH", "FAL_CFO")

    if equity is not None and equity < 0:
        context = (" Negative operating cash flow or working capital adds liquidity concern."
                   if any(value is not None and value < 0 for value in (cfo, working_capital)) else "")
        add("negative_equity", "review", "Negative book equity",
            "Review the source and drivers of the book deficit, funding and obligations." + context + funding_note, "DE")
    return findings


def observation(key, label, formula, direction, threshold, explanation, value, unit, **extra):
    issue = issue_for(value)
    value = numeric(value)
    flagged = None if value is None or threshold is None else (
        value < threshold - 1e-10 if direction == "below" else value > threshold + 1e-10
    )
    return {"id": key, "label": label, "formula": formula, "direction": direction,
            "threshold": threshold, "explanation": explanation, "value": value, "unit": unit,
            "flagged": flagged, "reason_code": issue, "unavailable_reason": MESSAGES.get(issue), **extra}


def composite_issue(score):
    issue = issue_for(score)
    code = issue if issue in {None, Issue.NON_FINITE, Issue.NUMERICAL_UNDERFLOW, Issue.INCOMPATIBLE_PERIODS,
                              Issue.NOT_APPLICABLE} else Issue.INCOMPLETE_COMPONENTS
    return {"reason_code": code, "reason": MESSAGES.get(code)}


def availability(item, current, prior, current_values, prior_values, current_fields, prior_fields, denominator_message):
    missing = []
    for statement, values, fields in ((current, current_values, current_fields), (prior, prior_values, prior_fields)):
        if statement is None:
            continue
        labels = [FIELDS[field] for field in fields if issue_for(values.get(field)) == Issue.MISSING_INPUTS]
        if labels:
            missing.append(f"FY {statement.fiscal_year}: {', '.join(labels)}")
    context = " · ".join(missing) if missing else denominator_message
    if item["reason_code"] != Issue.INCOMPATIBLE_PERIODS:
        item["unavailable_reason"] += " " + context


def same_calendar_boundary(left, right):
    return left.month == right.month and (left.day == right.day or
        left.day == monthrange(left.year, left.month)[1] and right.day == monthrange(right.year, right.month)[1])


def comparison_problem(current, prior):
    if prior.series != current.series or prior.fiscal_year != current.fiscal_year - 1:
        return "A comparable immediately preceding fiscal year in the same reporting series is required."
    if prior.end_month != current.end_month:
        return "fiscal year-end month changed or is known for only one period. Year-over-year ratios are unavailable."
    if current.fiscal_end is None or prior.fiscal_end is None:
        return None
    same_close = same_calendar_boundary(current.fiscal_end, prior.fiscal_end)
    if current.fiscal_start is None or prior.fiscal_start is None:
        return None if same_close else "disclosed fiscal closing days differ. Year-over-year ratios are unavailable."
    current_days = (current.fiscal_end - current.fiscal_start).days
    prior_days = (prior.fiscal_end - prior.fiscal_start).days
    contiguous = (current.fiscal_start - prior.fiscal_end).days == 1
    # Recurring calendar boundaries permit the one-day change from a leap year.
    calendar_match = (same_close and same_calendar_boundary(current.fiscal_start, prior.fiscal_start)
                      and current.fiscal_start.year == prior.fiscal_start.year + 1
                      and abs(current_days - prior_days) <= 1)
    if not contiguous or (current_days != prior_days and not calendar_match):
        return "disclosed fiscal intervals have unequal durations, a gap or an overlap. Year-over-year ratios are unavailable."


def receivables_comparison(current, prior, case, financial, gap, rec_growth, sales_growth, inputs):
    """Expose the WS-RWQ-01 comparison without changing its legacy REC calculation."""
    scope = None
    if financial:
        reason_code, reason = Issue.NOT_APPLICABLE, "The comparison is available for nonfinancial operating issuers."
    elif case is None or (case.company_type == "unclassified" and case.sector.strip().casefold() in {"", "unknown", "unclassified"}):
        reason_code, reason = Issue.MODEL_NOT_CONFIGURED, "Confirm a nonfinancial issuer classification or a known operating sector."
    elif prior is None or current.end_month is None:
        reason_code, reason = Issue.INCOMPATIBLE_PERIODS, "Supply the immediate prior year in the same reporting series and confirm both fiscal closing months."
    elif current.restated != prior.restated or any(
        warning in MIXED_VINTAGE_WARNINGS for row in (current, prior) for warning in row.warnings
    ):
        reason_code, reason = Issue.INCOMPATIBLE_PERIODS, "Check the filing versions and supply comparable net figures for both years. Restatement markers or source warnings differ."
    elif any(INCOMPATIBLE_RECEIVABLES_LABEL.search(trace["label"]) for item in inputs for trace in item["sources"]):
        reason_code, reason = Issue.INVALID_INPUT, "Confirm net trade receivables and net operating revenue. Gross, aged, overdue or unbilled amounts cannot substitute."
    elif any(trace["raw"] is None or not same_amount(trace["raw"] * UNITS[trace["unit"]], item["value"])
             for item in inputs if item["value"] is not None for trace in item["sources"]):
        reason_code, reason = Issue.INVALID_INPUT, "A retained source cell does not reconcile to the canonical amount. Review the mapping or enter an attributable manual figure."
    else:
        scope = ("disclosed_intervals" if current.fiscal_start and prior.fiscal_start else
                 "disclosed_closes" if current.fiscal_end and prior.fiscal_end else "closing_month")
        reason_code = issue_for(gap)
        reason = (f"{MESSAGES[reason_code]} Both prior-year amounts must be positive." if reason_code else None)
    return {"id": "WS-RWQ-01", "methodology_id": RECEIVABLES_COMPARISON_VERSION, "classification": "descriptive",
            "formula": RECEIVABLES_COMPARISON_FORMULA, "unit": "percentage_points",
            "value": None if reason_code else gap, "receivables_growth": None if reason_code else rec_growth,
            "revenue_growth": None if reason_code else sales_growth, "scope": scope,
            "reason_code": reason_code, "reason": reason, "inputs": inputs,
            "investigation_lead": reason_code is None and gap > 0}


def analyze_period(current, prior, case=None):
    if prior and comparison_problem(current, prior):
        prior = None
    a, b = metrics(current), metrics(prior)
    c = a.get

    def p(field):
        return b.get(field) if prior else Issue.INCOMPATIBLE_PERIODS

    margin = ratio(p("margin"), c("margin"))
    if not issue_for(margin) and p("margin") <= 0:
        margin = Issue.INVALID_INPUT
    values = {
        "DSRI": ratio(c("rec_share"), p("rec_share")),
        "GMI": margin,
        "AQI": ratio(c("residual"), p("residual")),
        "SGI": ratio(c("revenue"), p("revenue")),
        "DEPI": ratio(p("dep_rate"), c("dep_rate")),
        "SGAI": ratio(c("sga_share"), p("sga_share")),
        "LVGI": ratio(c("lev_share"), p("lev_share")),
        "TATA": c("tata")
    }
    contributions = {key: multiply(COEFFICIENTS[key], values[key]) for key in INDEX_RULES}
    indices = [
        observation(key, *rule, values[key], "percent" if key == "TATA" else "multiple",
                    coefficient=COEFFICIENTS[key], contribution=numeric(contributions[key]),
                    contribution_reason_code=issue_for(contributions[key]))
        for key, rule in INDEX_RULES.items()
    ]
    for item in indices:
        key = item["id"]
        fields = INDEX_FIELDS[key]
        item["inputs"] = financial_inputs(current, a, fields) + (financial_inputs(prior, b, fields) if prior and key != "TATA" else [])
        item["recommended_action"] = ("Confirm scope and supply a comparable preceding annual statement." if not prior and key != "TATA" else
                                     "Check the mapped source cells and supply missing figures or verify the denominator. Keep genuine zeros.")
        if item["value"] is not None:
            continue
        availability(item, current, prior, a, b, fields, fields if key != "TATA" else (), INDEX_BASES[key])
    score = combine(combine(*contributions.values()), INTERCEPT) if prior else Issue.INCOMPATIBLE_PERIODS
    m_score = numeric(score)
    status = "calculated" if m_score is not None else "incompatible_periods" if prior is None else "insufficient_inputs"
    financial = case is not None and excluded_financial(case)
    if financial:
        m_score, status, score = None, "not_applicable", Issue.NOT_APPLICABLE
    rec_growth = growth(c("receivables"), p("receivables"))
    sales_growth = growth(c("revenue"), p("revenue"))
    inv_growth = growth(c("inventory"), p("inventory"))
    cogs_growth = growth(c("cost_of_sales"), p("cost_of_sales"))
    ebit_growth = growth(c("ebit"), p("ebit"), True)
    pbt_growth = growth(c("pbt"), p("pbt"), True)
    current_assets, prior_assets = c("total_assets"), p("total_assets")
    accrual = combine(c("profit"), negate(c("operating_cash_flow")))
    average_assets = issue_for(current_assets, prior_assets)
    if average_assets is None:
        if min(current_assets, prior_assets) <= 0:
            average_assets = min(current_assets, prior_assets)
        else:
            total = combine(current_assets, prior_assets)
            average_assets = (current_assets / 2 + prior_assets / 2 if issue_for(total) else total / 2)
    tax_rate = ratio(c("tax_expense"), c("reported_pbt"))
    computed_pat = multiply(c("pbt"), combine(1, negate(tax_rate)))
    dr = ratio(c("receivables"), c("revenue"))
    di = ratio(c("inventory"), c("cost_of_sales"))
    dp = ratio(c("trade_payables"), c("cost_of_sales"))
    ccc = combine(dr, di, negate(dp))
    values = {
        "CASH": c("cash"), "REC": combine(rec_growth, negate(sales_growth)),
        "INV": combine(inv_growth, negate(cogs_growth)),
        "ACC": ratio(accrual, average_assets),
        "LEV": ratio(c("debt"), c("total_assets")),
        "FAL_CFO": c("cash"), "A2_CFO": ratio(c("operating_cash_flow"), computed_pat),
        "CFO_DEBT": ratio(c("operating_cash_flow"), c("debt")), "CFO_CL": ratio(c("operating_cash_flow"), c("current_liabilities")),
        "CFO_LTB": ratio(c("operating_cash_flow"), c("long_term_debt")),
        "CFO_CAPEX": ratio(c("operating_cash_flow"), combine(c("net_capex_base"), negate(p("net_capex_base")), c("depreciation"))),
        "DR": multiply(365, dr), "DI": multiply(365, di), "DP": multiply(365, dp), "CCC": multiply(365, ccc),
        "GPBDA": ratio(combine(c("revenue"), negate(c("cost_of_sales")), c("depreciation")), c("revenue")),
        "SALES_GROWTH": sales_growth, "REC_GROWTH": rec_growth, "INV_GROWTH": inv_growth, "COGS_GROWTH": cogs_growth,
        "WC": c("working_capital"),
        "DE": ratio(c("debt"), c("equity")), "DOL": ratio(ebit_growth, sales_growth, True),
        "DFL": ratio(pbt_growth, ebit_growth, True), "DCL": ratio(pbt_growth, sales_growth, True),
    }
    signals = [
        observation(key, label, formula, direction, threshold, explanation,
                    values[key], "multiple" if key == "CASH" else "percentage_points" if key in ("REC", "INV") else "percent",
                    weight=weight)
        for key, (label, formula, direction, threshold, weight, explanation) in SIGNAL_RULES.items()
    ]
    for signal in signals:
        if signal["value"] is None:
            availability(signal, current, prior, a, b, *REVIEW_FIELDS[signal["id"]])
    supplementary = [observation(key, *rule[:-1], values[key], rule[-1]) for key, rule in SUPPLEMENTARY.items()]
    for measure in supplementary:
        if measure["id"] == "FAL_CFO":
            measure["unavailable_reason"] = signals[0]["unavailable_reason"]
        elif measure["value"] is None and measure["id"] in {"WC", "REC_GROWTH", "INV_GROWTH", "SALES_GROWTH", "COGS_GROWTH",
                                                            "DR", "DI", "DP", "CCC", "CFO_DEBT", "CFO_LTB", "DE"}:
            fields, paired, denominator = {
                "WC": (("current_assets", "current_liabilities"), False, "Current assets and current liabilities must be available."),
                "REC_GROWTH": (("receivables",), True, "Prior trade receivables must be positive."),
                "INV_GROWTH": (("inventory",), True, "Prior inventory must be positive."),
                "SALES_GROWTH": (("revenue",), True, "Prior net operating revenue must be positive."),
                "COGS_GROWTH": (("cost_of_sales",), True, "Prior cost of sales must be positive."),
                "DR": (("receivables", "revenue"), False, "Net operating revenue must be positive."),
                "DI": (("inventory", "cost_of_sales"), False, "Cost of sales must be positive."),
                "DP": (("trade_payables", "cost_of_sales"), False, "Cost of sales must be positive."),
                "CCC": (("receivables", "revenue", "inventory", "trade_payables", "cost_of_sales"), False,
                        "Net operating revenue and cost of sales must be positive."),
                "CFO_DEBT": (("operating_cash_flow", "debt"), False, "Interest-bearing borrowings must be positive."),
                "CFO_LTB": (("operating_cash_flow", "long_term_debt"), False, "Long-term borrowings must be positive."),
                "DE": (("debt", "equity"), False, "Total book equity must be positive."),
            }[measure["id"]]
            availability(measure, current, prior, a, b, fields, fields if paired else (), denominator)
    evaluated = [item for item in signals if item["value"] is not None]
    flags = [item for item in evaluated if item["flagged"]]
    review_score = int(100 * sum(item["weight"] for item in flags) / sum(item["weight"] for item in evaluated) + .5) if len(evaluated) >= 3 else None
    if review_score is None:
        priority = "Insufficient data"
    elif review_score >= 60:
        priority = "High"
    elif review_score >= 30:
        priority = "Moderate"
    else:
        priority = "Low"
    return {
        "year": current.fiscal_year, "prior_year": prior.fiscal_year if prior else None,
        "currency": current.currency, "basis": current.basis, "cfo": numeric(c("operating_cash_flow")), "pat": numeric(c("profit")),
        "warnings": reconcile(current),
        "beneish": {"score": m_score, "threshold": M_THRESHOLD, "flagged": None if m_score is None else m_score > M_THRESHOLD,
                    "intercept": INTERCEPT, "indices": indices, "status": status, **composite_issue(score)},
        "altman": altman(case, current, a) if case else None,
        "financial_inputs": financial_inputs(current, a, (*FIELDS, "ebit", "pbt", "working_capital")),
        "interpretations": financial_interpretations(current, a, b, case),
        "receivables_comparison": receivables_comparison(current, prior, case, financial, values["REC"], rec_growth, sales_growth,
            next(item["inputs"] for item in indices if item["id"] == "DSRI")),
        "signals": signals,
        "supplementary": supplementary,
        "priority": priority, "review_score": review_score, "review_reason_code": Issue.MISSING_INPUTS if review_score is None else None,
        "coverage": len(evaluated), "flag_count": len(flags)
    }


def digits_of(values):
    return [int(Decimal(str(abs(value))).as_tuple().digits[0]) for value in values]


def coursework_digits_of(values):
    with localcontext() as context:
        context.rounding = ROUND_HALF_UP
        return [int(format(Decimal(str(value)), ".2E")[0]) for value in values]


def simulate_ks_null(n, probabilities, trials, seed, alpha):
    simulated = multinomial.rvs(n, probabilities, size=trials, random_state=np.random.default_rng(seed))
    statistics = np.max(np.abs(np.cumsum(simulated / n - probabilities, axis=1)), axis=1)
    if not np.isfinite(statistics).all():
        return None, None
    return np.sort(statistics), float(np.quantile(statistics, 1 - alpha, method="higher"))


def analyze_digits(sample: DigitSample, *, simulate=simulate_ks_null):
    return analyze_digit_values(sample.values, sample.name, sample.source, sample.eligible,
                                sample.non_finite_count, simulate=simulate)


def analyze_digit_values(values, name, source, eligible, non_finite=0, *, simulate=simulate_ks_null):
    amounts = [abs(value) for value in values if not issue_for(value) and value != 0]
    non_finite += sum(issue_for(value) == Issue.NON_FINITE for value in values)
    n = len(amounts)
    counts = np.bincount(digits_of(amounts), minlength=10)[1:]
    observed = counts / n if n else None
    gaps = np.cumsum(observed - BENFORD_P) if n else None
    d_stat = numeric(float(np.max(np.abs(gaps)))) if n else None
    span = log10(max(amounts)) - log10(min(amounts)) if amounts else None
    reasons = []
    if non_finite:
        reasons.append(f"{non_finite} non-finite observations were excluded. Recheck the sample before inference.")
    if n and d_stat is None:
        reasons.append(MESSAGES[Issue.NON_FINITE])
    if n <= 40:
        reasons.append("At least 41 non-zero observations are required for this screen.")
    if span is not None and span < 2:
        reasons.append("The largest amount must be at least 100 times the smallest non-zero amount.")
    if not eligible:
        reasons.append("Confirm the population is comparable and naturally occurring, without assigned numbers, cutoffs or repeated subtotals.")
    p_value = critical = coursework_d = coursework_cutoff = None
    coursework_counts = None
    if n:
        coursework_counts = np.bincount(coursework_digits_of(amounts), minlength=10)[1:]
        coursework_d = float(np.max(np.abs(np.cumsum(coursework_counts / n - FAL_P))))
        coursework_cutoff = 1.36 / n**.5
    if not reasons and d_stat is not None:
        simulated_d, critical = simulate(n, BENFORD_P, TRIALS, SEED, ALPHA)
        if simulated_d is not None:
            at_or_above = TRIALS - int(np.searchsorted(simulated_d, d_stat - 1e-12, side="left"))
            p_value = (1 + at_or_above) / (TRIALS + 1)
        else:
            reasons.append(MESSAGES[Issue.NON_FINITE])
    statistic_issue = None if d_stat is not None else Issue.NON_FINITE if n or non_finite else Issue.NO_OBSERVATIONS
    inference_issue = None if p_value is not None else (
        Issue.NON_FINITE if non_finite or MESSAGES[Issue.NON_FINITE] in reasons else statistic_issue or Issue.UNSUITABLE_SAMPLE
    )
    return {
        "name": name, "source": source, "n": n, "excluded": len(values) - n,
        "orders_of_magnitude": span, "suitable": p_value is not None, "reasons": reasons,
        "reason_code": inference_issue, "reason": MESSAGES.get(inference_issue),
        "statistic_reason_code": statistic_issue, "non_finite_excluded": non_finite,
        "statistic": d_stat, "p_value": p_value, "critical": critical, "alpha": ALPHA,
        "trials": TRIALS if p_value is not None else 0, "flagged": None if p_value is None else p_value <= ALPHA,
        "coursework_d": coursework_d, "coursework_cutoff": coursework_cutoff,
        "coursework_counts": coursework_counts.tolist() if coursework_counts is not None else None,
        "digits": [{"digit": int(d), "count": int(counts[i]), "observed": float(observed[i]) if n else None,
                    "expected": float(BENFORD_P[i]), "cumulative_gap": float(gaps[i]) if n else None} for i, d in enumerate(DIGITS)]
    }


def reconcile(statement):
    a = statement.amounts.get
    derived = metrics(statement)
    warnings = list(statement.warnings)
    if statement.restated:
        warnings.append("This statement is marked as restated. Confirm that comparative figures use a consistent vintage.")
    for name, expected, reported in (
        ("Assets versus liabilities and equity", a("total_assets"), a("total_liabilities_equity")),
        ("Current plus non-current assets", combine(a("current_assets"), a("noncurrent_assets")), a("total_assets")),
        ("Liabilities plus equity", combine(derived.get("total_liabilities"), derived.get("equity")), a("total_assets")),
        ("Opening cash plus change versus closing cash", combine(a("opening_cash"), a("cash_change")), a("closing_cash")),
        ("Short- and long-term borrowings versus total debt", combine(a("short_term_debt"), a("long_term_debt")), a("debt")),
    ):
        difference = combine(expected, negate(reported))
        if difference == Issue.NON_FINITE:
            warnings.append(f"{name}: {MESSAGES[Issue.NON_FINITE]}")
        elif not issue_for(difference) and abs(difference) > max(.03, .001 * max(abs(expected), abs(reported))):
            warnings.append(f"{name} do not reconcile (difference {difference:,.4g} crore {statement.currency}).")
    if any(issue_for(a(field)) for field in ("revenue", "profit", "operating_cash_flow", "total_assets")):
        warnings.append("Incomplete statements. At least one of net revenue, reported PAT, CFO or total assets is unavailable.")
    return list(dict.fromkeys(warnings))


def history_series(case):
    groups = {}
    for row in case.statements:
        groups.setdefault(row.series, []).append(row)
    for rows in groups.values():
        rows.sort(key=lambda row: row.fiscal_year)
    return sorted(groups.values(), key=lambda rows: (
        rows[-1].fiscal_year, rows[-1].basis == "Consolidated", len(rows), rows[-1].currency), reverse=True)


def digit_history(samples, basis, currency, years=None, *, annual_analyzer=analyze_digits, pool_analyzer=analyze_digit_values):
    samples = sorted((sample for sample in samples if sample.basis == basis and sample.currency == currency
                      and (years is None or sample.fiscal_year in years)), key=lambda sample: sample.fiscal_year)
    annual = [{"year": sample.fiscal_year, "result": annual_analyzer(sample)} for sample in samples]
    conditions = len(samples) >= 2 and all(sample.eligible and sample.independent_across_years and sample.population
                                          and sample.unit for sample in samples)
    same_population = len({(sample.population, sample.unit) for sample in samples}) == 1
    pooled = None
    reason = None
    if not conditions or not same_population:
        reason = "Pooling requires at least two eligible, non-overlapping annual samples with the same population identifier and unit."
    elif len({tuple(sample.values) for sample in samples}) != len(samples):
        reason = "Two annual samples have identical observations in the same order. Verify that they are independent before pooling."
    else:
        values = [value for sample in samples for value in sample.values]
        if len(values) > 20000:
            reason = "The pooled sample exceeds the 20,000-observation processing limit."
        else:
            pooled = pool_analyzer(values, f"{samples[0].population} · {len(samples)} fiscal years",
                                          ", ".join(str(sample.fiscal_year) for sample in samples), True,
                                          sum(sample.non_finite_count for sample in samples))
            if not pooled["suitable"]:
                reason = "The combined population does not meet the requirements for inference. " + (pooled["reason"] or "")
    return {"annual": annual, "pooled": pooled, "pool_reason": reason,
            "pool_reason_code": pooled["reason_code"] if pooled else Issue.UNSUITABLE_SAMPLE if reason else None,
            "years": [sample.fiscal_year for sample in samples]}


def statement_digits(case, series, statement, start=None, end=None):
    if statement not in {"Balance sheet", "Profit and loss", "Cash flow"}:
        raise ValueError("Choose one statement population")
    groups = history_series(case)
    rows = next((group for group in groups if group[0].series == series), None) if series else groups[0]
    if not rows:
        raise ValueError("Unknown reporting series")
    periods = [row for row in rows if (start is None or row.fiscal_year >= start) and (end is None or row.fiscal_year <= end)]
    entries, candidates = [], defaultdict(list)
    for row in periods:
        for item in row.observations:
            if item.statement != statement:
                continue
            source = item.source
            amount = multiply(source.raw, UNITS[source.unit])
            issue = Issue.NON_FINITE if non_finite_amount(source.raw_value) else issue_for(amount)
            reason = MESSAGES[issue] if issue == Issue.NON_FINITE else item.reason or (
                "Blank or zero monetary amount" if numeric(amount) is None or amount == 0 else None)
            entry = {"year": row.fiscal_year, "source": {**source.model_dump(), "raw": numeric(source.raw)},
                     "value": numeric(amount), "reason": reason, "reason_code": issue}
            entries.append(entry)
            if not reason:
                key = (row.fiscal_year, re.sub(r"[^a-z0-9]", "", source.label.lower()))
                candidates[key].append(entry)
    for duplicates in candidates.values():
        if len(duplicates) > 1:
            if len({item["value"] for item in duplicates}) > 1:
                for item in duplicates:
                    item["reason"] = "Conflicting overlapping source line"
            else:
                for item in duplicates[1:]:
                    item["reason"] = "Repeated source line for the same statement and fiscal year"
    included = [item for item in entries if item["reason"] is None]
    excluded = Counter(item["reason"] for item in entries if item["reason"])
    years = sorted({item["year"] for item in entries})
    included_years = {item["year"] for item in included}
    units = {item["source"]["unit"] for item in included}
    fiscal_closes = {row.end_month for row in periods if row.fiscal_year in included_years}
    reasons = ["Statement line items are dependent or constrained accounting disclosures. This population is descriptive only.",
               "Use an independently reviewed transaction population for discrete KS inference."]
    report = None
    report_issue = Issue.UNSUITABLE_SAMPLE
    if len(included_years) > 1 and (len(units) > 1 or len(fiscal_closes) > 1):
        report_issue = Issue.INCOMPATIBLE_PERIODS
        reasons.append("Descriptive pooling was withheld because source reporting units or fiscal closing months differ.")
    elif len(included) > 20000:
        reasons.append("The requested population exceeds the 20,000-observation limit.")
    elif included:
        report = analyze_digit_values([item["value"] for item in included], f"{statement} line items",
                                      "Moneycontrol statement exhibits", False)
        report["reasons"] = [*reasons, *[r for r in report["reasons"] if not r.startswith("Confirm")]]
    else:
        report_issue = Issue.NO_OBSERVATIONS
    if not entries:
        reasons.append("No original Moneycontrol line items are stored for this selection. Re-upload the original workbooks if needed.")
    return {"population": "Financial statement line items", "statement": statement,
            "basis": rows[0].basis, "currency": rows[0].currency, "years": years,
            "files": sorted({item["source"]["file"] for item in entries}), "included": len(included),
            "excluded": dict(excluded), "entries": entries, "result": report, "reasons": reasons,
            "reason_code": report_issue,
            "magnitude": {"min": min(abs(item["value"]) for item in included),
                          "max": max(abs(item["value"]) for item in included)} if included else None}


def analyze(case: CompanyCase, include_digits=True, series=None, start=None, end=None, *,
            period_analyzer=analyze_period, sample_analyzer=analyze_digits, history_analyzer=digit_history):
    groups = history_series(case)
    statements = next((rows for rows in groups if rows[0].series == series), None) if series else groups[0]
    if statements is None:
        raise ValueError("Unknown reporting series")
    by_year = {row.fiscal_year: row for row in statements}
    periods, diagnostics = [], []
    for row in statements:
        if (start is not None and row.fiscal_year < start) or (end is not None and row.fiscal_year > end):
            continue
        prior = by_year.get(row.fiscal_year - 1)
        problem = comparison_problem(row, prior) if prior else None
        if problem:
            diagnostics.append(f"FY {row.fiscal_year}: {problem}")
            prior = None
        elif not prior and row is not statements[0]:
            diagnostics.append(f"FY {row.fiscal_year}: preceding fiscal year is missing in this reporting series.")
        periods.append(period_analyzer(row, prior, case))
    if len(groups) > 1:
        diagnostics.append("Separate reporting series are available. Figures from different bases or currencies are never paired.")
    if not periods:
        raise ValueError("No available fiscal years in the requested range")
    return {"periods": periods, "diagnostics": diagnostics, "series": statements[0].series,
            "benford": sample_analyzer(case.sample) if include_digits and case.sample else None,
            "digit_history": history_analyzer(case.samples, statements[0].basis, statements[0].currency,
                                           {row["year"] for row in periods}) if include_digits else None}
