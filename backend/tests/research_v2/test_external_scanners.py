from __future__ import annotations

import numpy as np
import pandas as pd

from app.domains.research_v2.external_scanners import SCANNER_DEFINITIONS, evaluate_external_scanners


def _daily(rows: int = 280) -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-01", periods=rows, tz="UTC")
    close = np.linspace(100.0, 180.0, rows)
    return pd.DataFrame({"date": dates, "open": close - 1, "high": close + 2, "low": close - 2, "close": close, "volume": np.full(rows, 250_000.0)})


def test_registry_preserves_all_user_rules_and_duplicate_provenance() -> None:
    assert len(SCANNER_DEFINITIONS) == 13
    duplicate = next(item for item in SCANNER_DEFINITIONS if item.scanner_id.endswith("alias"))
    assert duplicate.duplicate_of == "custom_05_21d_volume_breakout"


def test_missing_provider_data_is_explicit_not_a_false_signal() -> None:
    results = evaluate_external_scanners(_daily())
    by_id = {item.scanner_id: item for item in results}
    assert by_id["custom_09_ema20_microstructure"].status == "DATA_REQUIRED"
    assert "buyer_initiated_trades" in by_id["custom_09_ema20_microstructure"].reason
    assert by_id["custom_11_250d_trend_template"].status == "DATA_REQUIRED"
    assert "chartink_reference_33489" in by_id["custom_11_250d_trend_template"].reason


def test_rule_six_reuses_rule_five_result_without_second_calculation() -> None:
    results = evaluate_external_scanners(_daily())
    by_id = {item.scanner_id: item for item in results}
    assert by_id["custom_06_21d_volume_breakout_alias"].duplicate_of == "custom_05_21d_volume_breakout"
    assert by_id["custom_06_21d_volume_breakout_alias"].status == by_id["custom_05_21d_volume_breakout"].status


def test_intraday_candle_numbers_follow_chartink_session_index_semantics() -> None:
    daily = _daily()
    daily.loc[daily.index[-1], "volume"] = 400_000
    daily.loc[daily.index[-6:-1], "volume"] = 200_000
    minute_15 = pd.DataFrame({"open": [100.0] * 22, "high": [100.0] * 22, "low": [100.0] * 22, "close": [100.0] * 18 + [107.0, 100.0, 100.0, 100.0], "volume": [1.0] * 22})
    minute_5 = pd.DataFrame({"open": [100.0] * 74, "high": [100.0] * 74, "low": [100.0] * 74, "close": [100.0] * 66 + [103.0] + [100.0] * 7, "volume": [1.0] * 74})
    result = {item.scanner_id: item for item in evaluate_external_scanners(daily, minute_15=minute_15, minute_5=minute_5, market_cap_cr=350)}["custom_07_session_momentum"]
    assert result.status == "MATCH"
    assert result.evidence["best_15m_move_pct"] == 7.0
    assert result.evidence["best_5m_move_pct"] == 3.0


def test_vcp_tight_matches_a_four_day_flat_band_with_emas_inside() -> None:
    daily = _daily(rows=80)
    daily.loc[:, ["open", "high", "low", "close"]] = 100.0

    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily, market_cap_cr=800)
    }["custom_12_vcp_tight"]

    assert result.status == "MATCH"
    assert result.evidence["band_width_pct"] == 0.0
    assert result.evidence["ema_inside_band"] is True


def test_rvb_breakout_chartink_requires_a_fresh_break_after_four_day_squeeze() -> None:
    close = np.array([100.0] * 60 + [102.0])
    daily = pd.DataFrame(
        {
            "date": pd.bdate_range("2026-01-01", periods=len(close), tz="UTC"),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1.0,
        }
    )

    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily, market_cap_cr=300)
    }["custom_03_rvb_expansion"]

    assert result.label == "RVB Breakout (Chartink)"
    assert result.status == "MATCH"
    assert result.evidence["upper_flat_4"] is True
    assert result.evidence["lower_rising_4"] is True


def test_vcp_scanner_by_sunil_gurjar_uses_weekly_range_and_daily_smas() -> None:
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(_daily(rows=280), market_cap_cr=30_000)
    }["custom_13_vcp_sunil_gurjar"]

    assert result.status == "MATCH"
    assert result.evidence["close"] >= result.evidence["highest_weekly_low_52w"]
