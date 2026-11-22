"""Dated settlement-regime rules, independent of research engines."""
T2T_SERIES = frozenset({"BE", "BZ", "ST", "SZ", "RT", "ID"})

def delivery_regime(row):
    value = getattr(row, "series", None) if row is not None else None
    series = str(value).strip().upper() if value is not None else ""
    if series in T2T_SERIES or series == "T2T":
        return "T2T"
    if series == "MIXED":
        return "MIXED"
    return "NORMAL" if series and series not in {"NAN", "NONE", "<NA>"} else "UNKNOWN"


def comparable_delivery_regime(rows):
    regimes = [delivery_regime(row) for row in rows]
    known = set(regimes) - {"UNKNOWN"}
    # Never splice forced delivery into a normal-settlement baseline. A T2T
    # baseline also needs dated evidence for every slot, not today's series
    # copied retrospectively onto older rows.
    return "MIXED" not in known and len(known) <= 1 and not ("T2T" in known and "UNKNOWN" in regimes)

