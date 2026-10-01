from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.domains.research_v2.personal_setup_profile import (
    DEFAULT_PERSONAL_SETUP_PROFILE,
    PersonalEntryMode,
    PersonalSetupProfile,
)


def test_default_profile_matches_confirmed_user_preferences():
    profile = DEFAULT_PERSONAL_SETUP_PROFILE

    assert profile.entry_mode == PersonalEntryMode.CONFIRMED_CLOSE
    assert profile.allow_short_intraday_or_fno is True
    assert profile.minimum_reward_to_risk == Decimal("2.00")
    assert profile.require_volume_confirmation_for_breakout is True
    assert profile.anchor_timeframes == ("M", "W", "D")
    assert profile.confirmation_timeframe == "1H"
    assert profile.entry_timeframe == "15m"


def test_profile_rejects_same_confirmation_and_entry_timeframe():
    with pytest.raises(ValidationError, match="confirmation and entry timeframes"):
        PersonalSetupProfile(confirmation_timeframe="15m", entry_timeframe="15m")


def test_confirmed_close_requires_confirmed_candles():
    with pytest.raises(ValidationError, match="confirmed candles"):
        PersonalSetupProfile(require_confirmed_candle=False)
