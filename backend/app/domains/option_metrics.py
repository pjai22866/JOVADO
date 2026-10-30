"""Source-independent option OI calculations shared by every display surface.

OI must have one consistent unit across a chain. No monetary payout is exposed:
contracts versus underlying units scale payout, but not its minimizing strike
when the contract lot is common. Missing legs never become zero observations.
"""
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json

CALCULATION_VERSION = "option-oi-v1"
MAX_STRIKES = 500


def decimal_number(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def minimum_payout(calls, puts):
    """Exact minimum on quoted strikes; lowest strike wins a payout tie."""
    strikes = sorted({strike for strike, _ in calls + puts})
    if not calls or not puts or len(strikes) > MAX_STRIKES:
        return None
    return min(((settlement,
                 sum((oi * max(settlement - strike, Decimal(0)) for strike, oi in calls), Decimal(0))
                 + sum((oi * max(strike - settlement, Decimal(0)) for strike, oi in puts), Decimal(0)))
                for settlement in strikes), key=lambda item: (item[1], item[0]))


def option_oi_metrics(chain, *, identity, as_of, expiry, include_max_pain=True):
    """Accept paired strike rows; return metrics only for complete valid OI."""
    calls, puts, seen = [], [], set()
    paired = 0
    for row in chain:
        strike = decimal_number(row.get("strike"))
        if strike is None or strike <= 0 or strike in seen:
            raise ValueError("Invalid or duplicate option strike")
        seen.add(strike)
        values = []
        for side, target in (("call", calls), ("put", puts)):
            oi = decimal_number(row.get(side, {}).get("oi"))
            if oi is not None and oi < 0:
                raise ValueError("Negative option OI")
            values.append(oi)
            if oi is not None:
                target.append((strike, oi))
        paired += all(value is not None for value in values)
    complete = bool(chain) and paired == len(chain)
    call_total = sum((oi for _, oi in calls), Decimal(0))
    put_total = sum((oi for _, oi in puts), Decimal(0))
    pain = minimum_payout(calls, puts) if include_max_pain and complete and call_total + put_total > 0 else None
    fingerprint = json.dumps([identity, str(as_of), str(expiry),
                             [(str(k), str(v)) for k, v in sorted(calls)],
                             [(str(k), str(v)) for k, v in sorted(puts)]], separators=(",", ":"))
    def largest(rows):
        eligible = [(k, oi) for k, oi in rows if oi > 0]
        return float(min(eligible, key=lambda item: (-item[1], item[0]))[0]) if eligible else None
    return {"calculation_version": CALCULATION_VERSION,
            "snapshot_id": sha256(fingerprint.encode()).hexdigest()[:20],
            "strikes": len(chain), "paired_strikes": paired,
            "call_oi": float(call_total), "put_oi": float(put_total),
            "pcr": round(float(put_total / call_total), 3) if complete and call_total > 0 else None,
            "max_pain": float(pain[0]) if pain else None,
            "max_pain_reason": None if pain else "Requires paired OI, positive total OI and at most 500 strikes.",
            "resistance_strike": largest(calls) if complete else None,
            "support_strike": largest(puts) if complete else None,
            "coverage": "Returned strikes only; full listed-strike coverage is not independently verified.",
            "max_pain_scope": "Minimum OI-weighted intrinsic payout over returned strikes; excludes premiums and costs. Not a price target."}


def eod_option_snapshot(day, rows, *, symbol, include_max_pain=True):
    """One EOD projection for Home and Research, retaining absent legs."""
    eligible = [dict(row) for row in rows if str(row["expiry"]) >= str(day)]
    if not eligible:
        return None
    expiry = min(row["expiry"] for row in eligible)
    grouped = {}
    for row in eligible:
        if row["expiry"] != expiry:
            continue
        side = {"CE": "call", "C": "call", "PE": "put", "P": "put"}.get(str(row["option_type"]).upper())
        strike, oi = decimal_number(row["strike"]), decimal_number(row["oi"])
        if side is None or strike is None or strike <= 0 or oi is None or oi < 0:
            return None
        legs = grouped.setdefault(float(strike), {})
        if side in legs:
            return None
        close = decimal_number(row.get("close"))
        legs[side] = {"oi": float(oi), "ltp": float(close) if close is not None else None}
    chain = [{"strike": strike, "call": legs.get("call", {}), "put": legs.get("put", {})}
             for strike, legs in sorted(grouped.items())]
    metrics = option_oi_metrics(chain, identity=symbol, as_of=day, expiry=expiry, include_max_pain=include_max_pain)
    return {"available": True, "status": "EOD", "as_of": str(day), "expiry": str(expiry),
            "symbol": symbol, "chain": chain, **metrics,
            "scope": "Official completed-session NSE file; nearest active expiry. " + metrics["coverage"]
                     + " Missing legs suppress PCR/Max Pain. IV, Greeks and bid/ask unavailable in this file."}
