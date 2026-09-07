"""Intrabar buy/sell classification, exactly per the master prompt's
TradingView-compatible rule (footprint-project-master-prompt.md sec 4):

    close > open  -> BUY
    close < open  -> SELL
    close == open -> compare to the PREVIOUS intrabar's close:
                        current close > previous close -> BUY
                        current close < previous close -> SELL
                        current close == previous close -> same as previous

This is deliberately separate from the custom repeated-trade-size engine
(sec 4: "Do NOT mix the two algorithms into one opaque calculation").
"""
from __future__ import annotations

from typing import Literal, Sequence

Label = Literal["buy", "sell"]


def classify_intrabars(
    opens: Sequence[float], closes: Sequence[float], prior_close: float | None = None
) -> list[Label]:
    """opens/closes must be chronologically ordered within one session.
    prior_close is the previous session's last close, used only to break a
    tie on the very first bar; with no prior_close available, an opening
    tie defaults to BUY (documented, arbitrary, deterministic)."""
    labels: list[Label] = []
    prev_close = prior_close

    for open_, close_ in zip(opens, closes):
        if close_ > open_:
            label: Label = "buy"
        elif close_ < open_:
            label = "sell"
        elif prev_close is None:
            label = "buy"
        elif close_ > prev_close:
            label = "buy"
        elif close_ < prev_close:
            label = "sell"
        else:
            label = labels[-1] if labels else "buy"

        labels.append(label)
        prev_close = close_

    return labels
