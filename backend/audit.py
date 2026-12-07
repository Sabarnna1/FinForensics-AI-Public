"""Read-only comparisons for archived and current financial statements."""

from functools import cache
from math import isfinite

from .analysis import Issue, multiply, numeric, ratio, reconcile
from .models import FIELDS, different_exact_period


def compare_field(field, previous, current):
    old = previous.amounts.get(field)
    new = current.amounts.get(field) if current else None
    old_source = previous.provenance.get(field)
    new_source = current.provenance.get(field) if current else None
    old_issue = previous.amount_issues.get(field)
    new_issue = current.amount_issues.get(field) if current else None
    if current is None:
        change = "unavailable"
    elif old is None and new is not None:
        change = "added"
    elif old is not None and new is None:
        change = "removed"
    elif old != new:
        change = "modified"
    elif old_source != new_source or old_issue != new_issue:
        change = "evidence_changed"
    else:
        change = "unchanged"

    delta = percentage = None
    if current is None:
        reason = "current_unavailable"
    elif previous.end_month != current.end_month:
        reason = "different_fiscal_close"
    elif different_exact_period(previous, current):
        reason = "different_fiscal_interval"
    elif old is None or new is None:
        reason = ("non_finite" if "non_finite" in (old_issue, new_issue) else
                  "unavailable_input" if old_issue or new_issue else "missing_amount")
    else:
        delta = new - old
        if not isfinite(delta):
            delta, reason = None, "non_finite"
        elif old <= 0:
            reason = "zero_baseline" if old == 0 else "negative_baseline"
        else:
            value = multiply(ratio(delta, old), 100)
            percentage = numeric(value)
            reason = value.value if isinstance(value, Issue) else None
    return {"field": field, "label": FIELDS[field], "change": change, "previous": old, "current": new,
            "previous_source": old_source, "current_source": new_source, "previous_reason_code": old_issue,
            "current_reason_code": new_issue, "absolute_change": delta, "percentage_change": percentage,
            "percentage_reason": reason}


def revision_report(key, series, year, page):
    records, next_before_id = page
    current_warnings = cache(lambda index: reconcile(current_by_id[index]))
    current_by_id = {id(current): current for _, _, _, current in records if current is not None}
    items = []
    for revision_id, archived_at, previous, current in records:
        fields = set(previous.amounts) | set(previous.provenance) | set(previous.amount_issues)
        if current:
            fields.update(current.amounts.keys() | current.provenance.keys() | current.amount_issues.keys())
        items.append({"revision_id": revision_id, "archived_at": archived_at,
                      "previous": previous.model_dump(exclude={"observations"}),
                      "current": current.model_dump(exclude={"observations"}) if current else None,
                      "previous_reconciliation": reconcile(previous),
                      "current_reconciliation": current_warnings(id(current)) if current else [],
                      "fields": [compare_field(field, previous, current) for field in FIELDS if field in fields]})
    return {"case_id": key, "series": series, "year": year, "items": items, "next_before_id": next_before_id}
