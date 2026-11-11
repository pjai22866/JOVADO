"""End-of-day Chaikin Money Flow screeners with explicit signal definitions."""
from dataclasses import dataclass
from math import isfinite
from operator import gt, lt
from typing import Literal

from app.domains.research_v2.indicators import chaikin_money_flow

CMF_PERIOD = 21
PIVOT_WING = 2
PIVOT_LOOKBACK = 20
DIVERGENCE_SESSIONS = CMF_PERIOD + PIVOT_LOOKBACK + PIVOT_WING


@dataclass(frozen=True)
class VolumeCondition:
    id: str
    title: str
    group: str
    description: str
    kind: Literal["pressure", "cross", "divergence"]
    direction: Literal["bullish", "bearish"]
    minimum: float = 0
    maximum: float | None = None

    @property
    def required_sessions(self):
        if self.kind == "divergence":
            return DIVERGENCE_SESSIONS
        return CMF_PERIOD + int(self.kind == "cross")

    def card(self):
        return {key: getattr(self, key) for key in ("id", "title", "group", "description")}


def _pressure(strength, minimum, maximum, bullish):
    side = "buying" if bullish else "selling"
    sign = 1 if bullish else -1
    lower = f"CMF 21 {'≥' if bullish else '≤'} {sign * minimum:+.2f}"
    upper = f" and {'<' if bullish else '>'} {sign * maximum:+.2f}" if maximum is not None else ""
    return VolumeCondition(
        f"cmf_{strength.replace(' ', '_')}_{side}", f"CMF {strength.title()} {side.title()} Pressure",
        "Buying Pressure" if bullish else "Selling Pressure", f"{lower}{upper}.", "pressure",
        "bullish" if bullish else "bearish", minimum, maximum,
    )


VOLUME_CONDITIONS = {rule.id: rule for rule in (
    *(_pressure(strength, minimum, maximum, bullish)
      for bullish in (True, False)
      for strength, minimum, maximum in (("some", 0.05, 0.10), ("strong", 0.10, 0.20), ("very strong", 0.20, None))),
    VolumeCondition("cmf_bullish_cross", "CMF Bullish Trend Change", "Trend Change",
                    "CMF 21 moves from zero or below to strictly above zero.", "cross", "bullish"),
    VolumeCondition("cmf_bearish_cross", "CMF Bearish Trend Change", "Trend Change",
                    "CMF 21 moves from zero or above to strictly below zero.", "cross", "bearish"),
    VolumeCondition("cmf_bullish_divergence", "CMF Bullish Divergence", "Divergence",
                    "A newly confirmed lower swing low has a higher CMF 21 than the preceding swing low.",
                    "divergence", "bullish"),
    VolumeCondition("cmf_bearish_divergence", "CMF Bearish Divergence", "Divergence",
                    "A newly confirmed higher swing high has a lower CMF 21 than the preceding swing high.",
                    "divergence", "bearish"),
)}


def _valid_bar(row):
    if row is None:
        return False
    values = (row.low, row.high, row.close, row.volume)
    return (all(value is not None and isfinite(value) for value in values)
            and 0 < row.low <= row.close <= row.high and row.volume > 0)


def _cmf_at(rows, end):
    window = rows[end - CMF_PERIOD + 1:end + 1]
    return chaikin_money_flow(*(
        [float(getattr(row, field)) for row in window]
        for field in ("high", "low", "close", "volume")
    ), CMF_PERIOD)


def _divergence(rows, dates, bullish):
    field = "low" if bullish else "high"
    compares = lt if bullish else gt
    values = [getattr(row, field) for row in rows]
    latest = len(rows) - 1 - PIVOT_WING

    def is_pivot(i):
        return all(compares(values[i], values[j]) for j in range(i - PIVOT_WING, i + PIVOT_WING + 1) if j != i)

    if not is_pivot(latest):
        return False, []
    previous = next((i for i in range(latest - 1, latest - PIVOT_LOOKBACK - 1, -1) if is_pivot(i)), None)
    if previous is None:
        return False, []
    before, after = (_cmf_at(rows, i) for i in (previous, latest))
    pivots = [
        {"date": dates[i], "price": float(values[i]), "cmf": cmf}
        for i, cmf in ((previous, before), (latest, after))
    ]
    return compares(values[latest], values[previous]) and compares(before, after), pivots


def evaluate_volume(rule, rows, dates):
    latest = rows[-1] if rows else None
    result = {
        "close": float(latest.close) if _valid_bar(latest) else None,
        "volume": latest.volume if _valid_bar(latest) else None,
        "cmf": None, "previous_cmf": None, "pivots": [],
        "status": "DATA_REQUIRED", "reason": None,
    }
    if len(rows) != rule.required_sessions:
        result["reason"] = f"Needs {rule.required_sessions} completed NSE sessions."
        return result
    missing = [str(day) for day, row in zip(dates, rows) if not _valid_bar(row)]
    if missing:
        more = f" (+{len(missing) - 3} more)" if len(missing) > 3 else ""
        result["reason"] = f"Missing or invalid price/volume: {', '.join(missing[:3])}{more}."
        return result

    current = _cmf_at(rows, len(rows) - 1)
    result["cmf"] = current
    bullish = rule.direction == "bullish"
    if rule.kind == "pressure":
        signed = current if bullish else -current
        matched = signed >= rule.minimum and (rule.maximum is None or signed < rule.maximum)
    elif rule.kind == "cross":
        previous = _cmf_at(rows, len(rows) - 2)
        result["previous_cmf"] = previous
        matched = previous <= 0 < current if bullish else previous >= 0 > current
    else:
        matched, result["pivots"] = _divergence(rows, dates, bullish)
    result["status"] = "MATCH" if matched else "NO_MATCH"
    return result
