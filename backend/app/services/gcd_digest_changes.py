"""Compare the exact same cycle against the previous successfully delivered digest."""
from copy import deepcopy
from datetime import date


def cycle_key(candidate):
    cycle = candidate.get("cycle") or {}
    return "|".join(str(value or "") for value in (
        candidate.get("symbol"), cycle.get("cycle_id"),
        cycle.get("anchor_date"), cycle.get("direction"),
    ))


def signature(candidate):
    cycle = candidate.get("cycle") or {}
    participation = candidate.get("participation") or {}
    technical = candidate.get("technical") or {}
    validation = candidate.get("validation") or cycle.get("validation") or {}
    return {
        "seasonality": (candidate.get("seasonality") or {}).get("status"),
        "delivery": (participation.get("delivery") or {}).get("trend"),
        "obv": (participation.get("obv") or {}).get("trend"),
        "daily": (technical.get("daily") or {}).get("cycle_alignment"),
        "weekly": (technical.get("weekly") or {}).get("cycle_alignment"),
        "validation": validation.get("status"),
        "duration": cycle.get("window_sessions"),
        "years": cycle.get("sample_years"),
        "win_rate": cycle.get("win_rate_pct"),
    }


def compare_digest(quick, focus, previous, as_of):
    current = {"as_of": str(as_of), "cycles": {}}
    lists = {}
    for category, candidates in (("quick",quick),("focus",focus)):
        rows = []
        for original in candidates:
            row = deepcopy(original)
            key = cycle_key(row)
            evidence = signature(row)
            prior = (previous or {}).get("cycles",{}).get(key)
            changed = []
            if prior:
                changed = [field for field,value in evidence.items() if prior["evidence"].get(field)!=value]
                badge = ("Moved to Focus" if category=="focus" and prior["category"]=="quick"
                         else "Changed" if changed else "Unchanged")
            else:
                badge = "New" if previous else "First baseline"
            row["digest_comparison"] = {"label":badge,"changed":changed,
                "previous_as_of":(previous or {}).get("as_of")}
            anchor = (row.get("cycle") or {}).get("anchor_date")
            try:
                row["starts_in_calendar_days"] = (date.fromisoformat(str(anchor))-date.fromisoformat(str(as_of))).days
            except (ValueError,TypeError):
                row["starts_in_calendar_days"] = None
            current["cycles"][key] = {"category":category,"evidence":evidence}
            rows.append(row)
        lists[category] = rows
    return lists,current
