"""User-defined rules over the same completed candles as preset screeners."""
from math import fsum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat, model_validator

from app.domains.technical_screener.sma import PERIODS_BY_TIMEFRAME, compare_values, valid_close

Operator = Literal["above", "below", "cross_above", "cross_below", "near_above", "near_below"]


class Operand(BaseModel):
    kind: Literal["price", "sma", "fixed"]
    value: Annotated[FiniteFloat, Field(gt=0)] | None = None


class Rule(BaseModel):
    left: Operand
    operator: Operator
    right: Operand
    proximity_pct: Annotated[FiniteFloat, Field(gt=0, le=10)] = 1

    @property
    def required_bars(self):
        longest = max(int(operand.value) if operand.kind == "sma" else 1 for operand in (self.left, self.right))
        return longest + int(self.operator.startswith("cross_"))


class CustomSma(BaseModel):
    timeframe: Literal["1D", "1H"] = "1D"
    index_name: str = ""
    base: Rule | None = None
    filters: list[Rule] = Field(default_factory=list, max_length=8)
    filter_mode: Literal["AND", "OR"] = "AND"
    trigger: Rule | None = None

    @property
    def rules(self):
        return [rule for rule in [self.base, *self.filters, self.trigger] if rule is not None]

    @model_validator(mode="after")
    def validate_rules(self):
        if not self.rules:
            raise ValueError("Add at least one rule")
        if self.trigger and not self.trigger.operator.startswith("cross_"):
            raise ValueError("Choose a crossover for the trigger")
        for rule in self.rules:
            if rule.left == rule.right or (rule.left.kind == rule.right.kind == "fixed"):
                raise ValueError("Compare two different values, including price or an SMA")
            for operand in (rule.left, rule.right):
                if operand.kind == "sma" and operand.value not in PERIODS_BY_TIMEFRAME[self.timeframe]:
                    raise ValueError("Choose an approved SMA period for this timeframe")
                if operand.kind == "fixed" and operand.value is None:
                    raise ValueError("Enter a positive fixed price")
                if operand.kind == "price" and operand.value is not None:
                    raise ValueError("Price uses the candle close")
        return self

    @property
    def required_bars(self):
        return max(rule.required_bars for rule in self.rules)


def evaluate_custom(closes, settings):
    def value(operand, offset):
        if operand.kind == "fixed":
            return operand.value
        count = int(operand.value) if operand.kind == "sma" else 1
        end = len(closes) - offset
        if end < count:
            return None
        window = [valid_close(close) for close in closes[end - count:end]]
        return None if None in window else fsum(window) / count

    def evaluate(rule):
        lhs, rhs = value(rule.left, 0), value(rule.right, 0)
        crossing = rule.operator.startswith("cross_")
        previous_lhs = value(rule.left, 1) if crossing else None
        previous_rhs = value(rule.right, 1) if crossing else None
        matched = None
        if lhs is not None and rhs is not None and (not crossing or None not in (previous_lhs, previous_rhs)):
            matched = compare_values(rule.operator, lhs, rhs, previous_lhs, previous_rhs, rule.proximity_pct)
        return {"matched": matched, "lhs": lhs, "rhs": rhs, "previous_lhs": previous_lhs, "previous_rhs": previous_rhs}

    base = evaluate(settings.base) if settings.base else None
    filters = [evaluate(rule) for rule in settings.filters]
    trigger = evaluate(settings.trigger) if settings.trigger else None
    checks = [check["matched"] for check in (base, trigger) if check is not None]
    if filters:
        matches = [result["matched"] for result in filters]
        if settings.filter_mode == "AND":
            checks.append(False if False in matches else None if None in matches else True)
        else:
            checks.append(True if True in matches else None if None in matches else False)
    status = "NO_MATCH" if False in checks else "DATA_REQUIRED" if None in checks else "MATCH"
    return {
        "status": status,
        "reason": "A required rule is missing candle history" if status == "DATA_REQUIRED" else None,
        "required_bars": settings.required_bars,
        "rules": [result for result in [base, *filters, trigger] if result is not None],
    }
