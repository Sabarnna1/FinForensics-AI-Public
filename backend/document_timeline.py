"""Resolve filing status from reviewed calendar-date evidence, without storage readiness."""

from collections import defaultdict


def eligibility_date(event):
    if event["reviewed"]:
        return max(event["available_on"], event["effective_on"])
    return None


def resolve_operative(versions, events, as_of):
    cutoff = as_of.isoformat()
    corrected = {event["corrects_event"]: event["event_id"] for event in events if event["corrects_event"] is not None}

    def corrected_id(event_id):
        while event_id in corrected:
            event_id = corrected[event_id]
        return event_id

    leaves = [event for event in events if event["event_id"] not in corrected]
    publications = defaultdict(list)
    for event in leaves:
        if event["action"] == "publish":
            publications[event["version"]].append(event)

    eligible = []
    future_versions = []
    for version in versions:
        group = publications[version["version"]]
        clocks = [eligibility_date(event) for event in group]
        if not clocks or None in clocks:
            return "publication_unknown", None
        if min(clocks) > cutoff:
            future_versions.append(version["version"])
            continue
        dates = {tuple(event[key] for key in ("publication_date", "available_on", "effective_on")) for event in group}
        if len(dates) != 1:
            return "ambiguous_chronology", None
        eligible.append((clocks[0], version))
    if not eligible:
        return "not_available", None
    eligible.sort(key=lambda item: item[1]["version"])
    activation, operative = eligible[-1]
    if (any(a[0] >= b[0] for a, b in zip(eligible, eligible[1:]))
            or any(version < operative["version"] for version in future_versions)):
        return "ambiguous_chronology", None

    by_day = defaultdict(list)
    for event in leaves:
        if event["action"] == "publish" or event["version"] != operative["version"]:
            continue
        clock = eligibility_date(event)
        if clock is None:
            return "publication_unknown", None
        if clock <= cutoff:
            by_day[clock].append(event)
    withdrawal_ids = set()
    for day, group in sorted(by_day.items()):
        actions = {(event["action"], corrected_id(event["withdrawal_event"])) for event in group}
        if day <= activation or len(actions) != 1:
            return "ambiguous_chronology", None
        action, reversal = actions.pop()
        if action == "withdraw" and not withdrawal_ids:
            withdrawal_ids = {event["event_id"] for event in group}
        elif action == "reinstate" and reversal in withdrawal_ids:
            withdrawal_ids.clear()
        else:
            return "ambiguous_chronology", None

    if operative["deleted_at"]:
        return "revoked", operative
    return ("withdrawn" if withdrawal_ids else "operative"), operative
