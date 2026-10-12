from __future__ import annotations

import numpy as np
import pandas as pd

from app.domains.research_v2.external_scanners import SCANNER_DEFINITIONS, evaluate_external_scanners
from app.domains.research_v2.scanner_catalog import SCANNER_CATALOG


def _daily(rows: int = 280) -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-01", periods=rows, tz="UTC")
    close = np.linspace(100.0, 180.0, rows)
    return pd.DataFrame({"date": dates, "open": close - 1, "high": close + 2, "low": close - 2, "close": close, "volume": np.full(rows, 250_000.0)})


def test_registry_preserves_all_user_rules_and_duplicate_provenance() -> None:
    assert len(SCANNER_DEFINITIONS) == 21
    duplicate = next(item for item in SCANNER_DEFINITIONS if item.scanner_id.endswith("alias"))
    assert duplicate.duplicate_of == "custom_05_21d_volume_breakout"


def test_workspace_catalog_hides_the_exact_duplicate_rule() -> None:
    active_ids = {item.scanner_id for item in SCANNER_CATALOG}
    assert "custom_05_21d_volume_breakout" in active_ids
    assert "custom_06_21d_volume_breakout_alias" not in active_ids


def test_missing_provider_data_is_explicit_not_a_false_signal() -> None:
    results = evaluate_external_scanners(_daily())
    by_id = {item.scanner_id: item for item in results}
    assert by_id["custom_09_ema20_microstructure"].status == "DATA_REQUIRED"
    assert "buyer_initiated_trades" in by_id["custom_09_ema20_microstructure"].reason
    assert by_id["custom_11_250d_trend_template"].status == "DATA_REQUIRED"
    assert "chartink_reference_33489" in by_id["custom_11_250d_trend_template"].reason


def test_20_ema_chartink_has_one_authoritative_catalog_entry() -> None:
    entries = [item for item in SCANNER_CATALOG if item.label == "20 EMA (Chartink)"]
    assert len(entries) == 1
    assert entries[0].scanner_id == "custom_09_ema20_microstructure"
    assert entries[0].source_type == "user_formula"


def test_catalog_exposes_provider_requirements_for_formula_runs() -> None:
    entry = next(item for item in SCANNER_CATALOG if item.scanner_id == "custom_09_ema20_microstructure")
    assert entry.requires == ("market_cap_cr", "buyer_initiated_trades", "seller_initiated_trades")


def test_hourly_coil_explains_its_intraday_data_requirement() -> None:
    entry = next(item for item in SCANNER_CATALOG if item.scanner_id == "custom_02_hourly_ema_coil")
    assert entry.requires == ("60m_candles",)


def test_catalog_carries_formula_specific_history_requirements() -> None:
    conversion = next(item for item in SCANNER_CATALOG if item.scanner_id == "custom_20_conversion")
    school_b = next(item for item in SCANNER_CATALOG if item.scanner_id == "custom_19_sr_trading_school_b")

    assert conversion.history_days >= 1_750
    assert school_b.history_days >= 1_100


def test_formula_evaluation_can_limit_work_to_the_requested_scanner() -> None:
    results = evaluate_external_scanners(_daily(rows=30), scanner_ids=("custom_14_ema10_sma21_crossover",))

    assert [result.scanner_id for result in results] == ["custom_14_ema10_sma21_crossover"]


def test_ema10_sma21_crossover_requires_a_fresh_bullish_cross() -> None:
    daily = _daily(rows=30)
    daily.loc[:, ["open", "high", "low", "close"]] = 100.0
    daily.loc[daily.index[-2], "close"] = 90.0
    daily.loc[daily.index[-1], "close"] = 200.0
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily)
    }["custom_14_ema10_sma21_crossover"]
    assert result.status == "MATCH"
    assert result.evidence["ema10"] > result.evidence["sma21"]
    assert result.evidence["prior_ema10"] <= result.evidence["prior_sma21"]


def test_revised_abct_requires_strong_weekly_and_prior_month_rsi() -> None:
    daily = _daily(rows=420)
    daily.loc[:, "volume"] = 100_000
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily)
    }["custom_15_revised_abct_system"]
    assert result.status == "MATCH"
    assert result.evidence["weekly_rsi14"] > 60
    assert result.evidence["prior_month_rsi14"] > 60


def test_hourly_squeeze_uses_bollinger_width_against_atr() -> None:
    daily = _daily(rows=30)
    hourly = pd.DataFrame({
        "open": [100.0] * 30, "high": [101.0] * 30, "low": [99.0] * 30,
        "close": [100.0] * 30, "volume": [10_000.0] * 30,
    })
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily, hourly=hourly, market_cap_cr=5_000)
    }["custom_16_hourly_squeeze_breakout"]
    assert result.status == "MATCH"
    assert result.evidence["band_width"] <= result.evidence["max_band_width"]


def test_daily_squeeze_can_match_a_proved_daily_trigger_without_intraday_data() -> None:
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(_daily(rows=120))
    }["custom_17_daily_squeeze_breakout"]

    assert result.status == "MATCH"
    assert result.evidence["signal_side"] == "BULLISH"
    assert result.evidence["trigger"] == "daily RSI(14) > 60"


def test_daily_squeeze_waits_for_intraday_data_only_when_its_or_branches_need_it() -> None:
    daily = _daily(rows=120)
    daily.loc[:, ["open", "high", "low", "close"]] = 100.0
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily)
    }["custom_17_daily_squeeze_breakout"]

    assert result.status == "DATA_REQUIRED"
    assert "1H candles" in result.reason
    assert "15m candles" in result.reason
    assert "5m candles" in result.reason


def test_daily_squeeze_preserves_the_supplied_all_timeframe_bearish_branch() -> None:
    dates = pd.bdate_range("2025-01-01", periods=120, tz="UTC")
    closes = np.linspace(200.0, 100.0, 120)
    daily = pd.DataFrame({
        "date": dates,
        "open": closes,
        "high": closes + 1,
        "low": closes - 1,
        "close": closes,
        "volume": np.full(120, 250_000.0),
    })
    intraday_closes = np.linspace(200.0, 100.0, 30)
    intraday = pd.DataFrame({
        "open": intraday_closes,
        "high": intraday_closes + 1,
        "low": intraday_closes - 1,
        "close": intraday_closes,
        "volume": np.full(30, 10_000.0),
    })
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily, hourly=intraday, minute_15=intraday, minute_5=intraday)
    }["custom_17_daily_squeeze_breakout"]

    assert result.status == "MATCH"
    assert result.evidence["signal_side"] == "BEARISH"


def test_sr_trading_school_a_preserves_the_supplied_sma_close_volume_term() -> None:
    daily = _daily(rows=280)
    daily.loc[daily.index[-1], ["open", "high", "low", "close"]] = [229.0, 232.0, 228.0, 230.0]
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily)
    }["custom_18_sr_trading_school_a"]

    assert result.status == "MATCH"
    assert result.evidence["volume"] > result.evidence["sma_close20"]
    assert result.evidence["close"] > result.evidence["daily_upper_bollinger20"]
    assert result.evidence["close"] > result.evidence["weekly_upper_bollinger20"]


def test_sr_trading_school_b_requires_strengthening_rsi9_on_all_three_timeframes() -> None:
    rows = 900
    closes = np.r_[np.linspace(100.0, 90.0, 700), np.linspace(90.0, 250.0, 200)]
    daily = pd.DataFrame({
        "date": pd.bdate_range("2023-01-01", periods=rows, tz="UTC"),
        "open": closes - 0.5,
        "high": closes + 1,
        "low": closes - 1,
        "close": closes,
        "volume": np.full(rows, 250_000.0),
    })
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily)
    }["custom_19_sr_trading_school_b"]

    assert result.status == "MATCH"
    assert result.evidence["daily_rsi9"] > 50
    assert result.evidence["weekly_rsi9"] > 50
    assert result.evidence["monthly_rsi9"] > 50


def test_conversion_requires_a_compressed_weekly_ema_stack_and_breakout() -> None:
    rows = 1_150
    closes = np.linspace(50.0, 120.0, rows)
    daily = pd.DataFrame({
        "date": pd.bdate_range("2021-01-01", periods=rows, tz="UTC"),
        "open": closes - 0.5,
        "high": closes + 1,
        "low": closes - 1,
        "close": closes,
        "volume": np.full(rows, 250_000.0),
    })
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily)
    }["custom_20_conversion"]

    assert result.status == "MATCH"
    assert result.evidence["ema_compression_ratio"] <= 1.3
    assert result.evidence["weekly_close"] > result.evidence["ema20"]
    assert result.evidence["close_two_quarters_ago"] > 20


def test_npc_scan_uses_turnover_atr_volume_and_lower_range_close() -> None:
    daily = _daily(rows=120)
    daily.loc[:, ["open", "high", "low", "close"]] = [150.0, 152.0, 148.0, 150.0]
    daily.loc[:, "volume"] = 10_000_000.0
    daily.loc[daily.index[-1], ["open", "high", "low", "close", "volume"]] = [150.0, 200.0, 100.0, 120.0, 15_000_000.0]
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(daily)
    }["custom_21_npc_scan"]

    assert result.status == "MATCH"
    assert result.evidence["turnover_sma50"] > 700_000_000
    assert result.evidence["atr1"] > 1.2 * result.evidence["atr20"]
    assert result.evidence["volume"] > 1.2 * result.evidence["volume_sma20"]
    assert result.evidence["close"] < result.evidence["lower_60_threshold"]


def test_chatgpt_hourly_bo_uses_the_supplied_sma_rsi_and_price_window() -> None:
    rng = np.random.default_rng(1)
    closes = 180.0 + np.cumsum(np.r_[rng.normal(0.05, 0.5, 50), rng.normal(0.15, 0.6, 10)])
    hourly = pd.DataFrame({
        "open": closes - 0.5,
        "high": closes + 1.0,
        "low": closes - 1.0,
        "close": closes,
        "volume": np.full(len(closes), 10_000.0),
    })
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(_daily(), hourly=hourly)
    }["custom_22_chatgpt_hourly_bo"]

    assert result.status == "MATCH"
    assert result.evidence["close"] > result.evidence["sma50"]
    assert result.evidence["sma20"] > result.evidence["sma50"]
    assert 50 < result.evidence["rsi14"] < 65


def test_20_ema_chartink_rule_uses_the_supplied_microstructure_inputs() -> None:
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(
            _daily(rows=55),
            market_cap_cr=2,
            buyer_initiated_trades=200,
            seller_initiated_trades=200,
        )
    }["custom_09_ema20_microstructure"]

    assert result.label == "20 EMA (Chartink)"
    assert result.status == "MATCH"


def test_20_ema_chartink_rule_does_not_substitute_delivery_data_for_buyers_and_sellers() -> None:
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(
            _daily(rows=55),
            market_cap_cr=2,
            buyer_initiated_trades=199,
            seller_initiated_trades=200,
        )
    }["custom_09_ema20_microstructure"]

    assert result.status == "NO_MATCH"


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


def test_vcp_scanner_by_sunil_gurjar_uses_weekly_range_and_daily_smas() -> None:
    result = {
        item.scanner_id: item
        for item in evaluate_external_scanners(_daily(rows=280), market_cap_cr=30_000)
    }["custom_13_vcp_sunil_gurjar"]

    assert result.status == "MATCH"
    assert result.evidence["close"] >= result.evidence["highest_weekly_low_52w"]
