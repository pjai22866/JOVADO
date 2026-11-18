"""User-owned trading preferences for the deterministic setup engine.

This contract contains policy, not market calculations.  Keeping it separate
from the strategy families lets the user tune execution preferences without
changing the underlying research engines.
"""

from decimal import Decimal
from enum import StrEnum

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import ContractModel, MarketTimeframe


class PersonalEntryMode(StrEnum):
    CONFIRMED_CLOSE = "CONFIRMED_CLOSE"
    CLOSE_RETEST = "CLOSE_RETEST"


class PersonalTargetPolicy(StrEnum):
    NEAREST_VALID_THEN_MAJOR = "NEAREST_VALID_THEN_MAJOR"
    NEXT_MAJOR_ONLY = "NEXT_MAJOR_ONLY"


class PersonalSetupProfile(ContractModel):
    """Explicit, explainable defaults for the user's preferred trade plan."""

    name: str = Field(default="TradON Pullback Profile", min_length=1, max_length=96)
    preferred_families: tuple[str, ...] = (
        "LIQUIDITY_SWEEP_PULLBACK",
        "EMA_TREND_PULLBACK",
        "BREAKOUT_RETEST",
        "COMPRESSION_RELEASE",
        "HTF_REVERSAL",
    )
    anchor_timeframes: tuple[MarketTimeframe, ...] = (
        MarketTimeframe.MONTHLY,
        MarketTimeframe.WEEKLY,
        MarketTimeframe.DAILY,
    )
    confirmation_timeframe: MarketTimeframe = MarketTimeframe.HOURLY
    entry_timeframe: MarketTimeframe = MarketTimeframe.FIFTEEN_MINUTES
    entry_mode: PersonalEntryMode = PersonalEntryMode.CONFIRMED_CLOSE
    allow_short_intraday_or_fno: bool = True
    minimum_reward_to_risk: Decimal = Field(default=Decimal("2.00"), gt=0, le=10)
    target_policy: PersonalTargetPolicy = PersonalTargetPolicy.NEAREST_VALID_THEN_MAJOR
    stop_buffer_atr: Decimal = Field(default=Decimal("0.25"), ge=0, le=2)
    setup_expiry_bars: int = Field(default=6, ge=1, le=50)
    require_volume_confirmation_for_breakout: bool = True
    require_confirmed_candle: bool = True

    @model_validator(mode="after")
    def validate_timeframe_roles(self) -> PersonalSetupProfile:
        if self.confirmation_timeframe == self.entry_timeframe:
            raise ValueError("confirmation and entry timeframes must be different")
        if not self.anchor_timeframes:
            raise ValueError("at least one anchor timeframe is required")
        if self.entry_mode == PersonalEntryMode.CONFIRMED_CLOSE and not self.require_confirmed_candle:
            raise ValueError("confirmed-close entry mode requires confirmed candles")
        return self


DEFAULT_PERSONAL_SETUP_PROFILE = PersonalSetupProfile()
