"""Composition contract for existing daily screener rules."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

Mode = Literal["AND", "OR"]
Family = Literal["sma", "delivery", "ohlc", "price-action", "candlestick", "trend",
                 "volume", "oscillators", "relative-strength"]


class DailyRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    family: Family
    condition: str = Field(min_length=1, max_length=80)
    period: int = 20
    long_period: int = 50
    proximity_pct: FiniteFloat = Field(default=1, gt=0, le=10)
    threshold: FiniteFloat | None = None
    eq_only: bool = False


class DailyRuleGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Mode = "AND"
    rules: list[DailyRule] = Field(min_length=1)


class CustomDaily(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Mode = "AND"
    groups: list[DailyRuleGroup] = Field(min_length=1)
    index_name: str = Field(default="", max_length=128)


def combine_checks(mode, statuses):
    """Return the known Boolean result where possible; preserve unknowns."""
    decisive = "NO_MATCH" if mode == "AND" else "MATCH"
    if decisive in statuses:
        return decisive
    if "DATA_REQUIRED" in statuses:
        return "DATA_REQUIRED"
    return "MATCH" if mode == "AND" else "NO_MATCH"


METRICS = {
    "sma": ("lhs", "rhs", "previous_lhs", "previous_rhs"),
    "delivery": ("delivery_pct", "weighted_delivery_20", "weighted_delivery_5", "regular_quantity_ratio", "regular_volume_ratio"),
    "ohlc": ("close", "reference_level", "change_pct"),
    "price-action": ("close", "reference_level", "change_pct"),
    "candlestick": ("open", "high", "low", "close"),
    "trend": ("trend_value", "trend_reference", "previous_trend_value"),
    "volume": ("volume", "cmf", "previous_cmf"),
    "oscillators": ("rsi", "previous_rsi"),
    "relative-strength": ("rs_vs_nifty", "rs_vs_sector", "rank"),
}


def rule_check(rule, record, missing_reason=None):
    if record is None:
        return ["DATA_REQUIRED", missing_reason or "No evaluation for this stock.", {}]
    status = record["status"]
    reason = record.get("reason")
    sector_rs = record.get("sector_rs", {})
    primary_sector = next(iter(sector_rs), None)
    metrics = {key: record[key] for key in METRICS[rule.family] if record.get(key) is not None}
    if rule.family == "relative-strength":
        sector_value = sector_rs.get(primary_sector)
        if sector_value is not None:
            metrics["rs_vs_sector"] = sector_value
        if primary_sector:
            metrics["sector"] = primary_sector
        if rule.condition == "sector_outperformance":
            status = ("DATA_REQUIRED" if sector_value is None else
                      "MATCH" if sector_value > rule.threshold else "NO_MATCH")
            reason = ("No sector benchmark is mapped to this stock." if not primary_sector else
                      "Matching stock and sector closes are incomplete.") if sector_value is None else None
        elif rule.condition == "nifty_outperformance" and status != "DATA_REQUIRED":
            status = "MATCH" if record["rs_vs_nifty"] > rule.threshold else "NO_MATCH"
    elif rule.family == "oscillators" and rule.threshold is not None and status != "DATA_REQUIRED":
        level = round(record["rsi"], 12)
        passed = level >= rule.threshold if rule.condition.endswith("minimum") else level <= rule.threshold
        status = "MATCH" if passed else "NO_MATCH"
    return [status, reason, metrics]
