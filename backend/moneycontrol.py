"""Verified annual Moneycontrol worksheet layouts and source-line sample policy."""
from collections import defaultdict
import re

PROFILES = {
    "Balance sheet": {
        "total_assets": "total assets", "noncurrent_investments": "non current investments",
        "current_assets": "total current assets", "noncurrent_assets": "total non current assets",
        "ppe": "tangible assets", "intangibles": "intangible assets", "cwip": "capital work in progress",
        "receivables": "trade receivables", "inventory": "inventories", "trade_payables": "trade payables",
        "current_liabilities": "total current liabilities", "noncurrent_liabilities": "total non current liabilities",
        "total_liabilities_equity": "total capital and liabilities", "owners_equity": "total shareholders funds",
        "minority_interest": "minority interest", "reserves_and_surplus": "total reserves and surplus",
        "long_term_debt": "long term borrowings", "short_term_debt": "short term borrowings",
    },
    "Profit and loss": {
        "revenue": "revenue from operations net", "profit": "profit loss for the period",
        "continuing_profit": "profit loss from continuing operations", "reported_pbt": "profit loss before tax",
        "tax_expense": "total tax expenses", "total_expenses": "total expenses", "sga": "other expenses",
        "finance_cost": "finance costs", "depreciation": "depreciation and amortisation expenses",
    },
    "Cash flow": {
        "operating_cash_flow": "net cashflow from operating activities", "opening_cash": "cash and cash equivalents begin of year",
        "closing_cash": "cash and cash equivalents end of year", "cash_change": "net inc dec in cash and cash equivalents",
    }
}
SIGNATURES = {
    "Balance sheet": {"total assets", "total current assets", "total capital and liabilities"},
    "Profit and loss": {"revenue from operations net", "total expenses", "profit loss for the period"},
    "Cash flow": {"net cashflow from operating activities", "cash and cash equivalents end of year"},
}
DETAILS = {
    "Balance sheet": {
        "equity share capital", "reserves and surplus", "minority interest", "long term borrowings",
        "deferred tax liabilities net", "other long term liabilities", "long term provisions", "short term borrowings",
        "trade payables", "other current liabilities", "short term provisions", "tangible assets", "intangible assets",
        "capital work in progress", "non current investments", "deferred tax assets net", "long term loans and advances",
        "other non current assets", "current investments", "inventories", "trade receivables", "cash and cash equivalents",
        "short term loans and advances", "othercurrentassets", "other current assets"
    },
    "Profit and loss": {
        "revenue from operations net", "other income", "cost of materials consumed", "purchase of stock in trade",
        "operating and direct expenses", "changes in inventories of fg wip and stock in trade", "employee benefit expenses",
        "finance costs", "depreciation and amortisation expenses", "other expenses", "exceptional items",
        "current tax", "deferred tax", "other direct taxes",
    },
    # The supplied cash-flow files expose section aggregates and the following adjustments.
    "Cash flow": {"foreign exchange gains losses", "adjustments on amalgamation merger demerger others"},
}


def profile(lines, has_amount, normalize):
    by_label = defaultdict(list)
    for slot, name in lines.items():
        by_label[normalize(name)].append(slot)
    matches = [kind for kind, keys in SIGNATURES.items()
               if all(any(has_amount(slot) for slot in by_label.get(key, ())) for key in keys)]
    if len(matches) != 1:
        return None
    kind = matches[0]
    mapping, ambiguous = {}, {}
    for field, label in PROFILES[kind].items():
        slots = by_label.get(label, [])
        if len(slots) > 1:
            slots = [slot for slot in slots if has_amount(slot)] or slots
        if len(slots) == 1:
            mapping[field] = slots[0]
        elif slots:
            ambiguous[field] = slots
    return kind, mapping, ambiguous


def exclusion(kind, label, raw):
    if re.search(r"\b(eps|ratio|percentage|per share|number of shares|share count|date)\b", label):
        return "Non-monetary measure"
    if raw is None:
        return "Blank, text, or non-numeric cell"
    if raw == 0:
        return "Reported zero"
    if label not in DETAILS[kind]:
        return "Aggregate, subtotal, overlapping disclosure, or unclassified item"
    return None
