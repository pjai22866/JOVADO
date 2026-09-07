CONFIG = {
    # RSI
    "rsi_buy_low": 22, "rsi_buy_high": 50,
    "rsi_sell_low": 70, "rsi_sell_high": 85,

    # Proximity
    "level_proximity_pct": 2.0,

    # Fibonacci
    "fib_golden_start": 38.2, "fib_golden_end": 61.8, "fib_broken": 78.6,
    "support_near_pct": 2.0, "support_sl_pct": 1.0,
    "support_confluence_pct": 0.5, "rr_opportunity_ratio": 1.5,

    # Pullback
    "pullback_vol_decline_pct": -10, "pullback_rsi_floor": 35,
    "pullback_severe_penalty": -15,  # when quality < 30

    # Delivery — multi-window
    "delivery_5d_days": 5, "delivery_10d_days": 10, "delivery_20d_days": 20,
    "delivery_accum_min_ratio": 0.6,  # 60% of days above avg = accumulation
    "delivery_shock_threshold": 1.3,

    # Volume
    "vol_dry": 0.5, "vol_surge": 1.5, "vol_climax": 2.0,

    # R:R minimums (HARD filters)
    "rr_swing": 2.0, "rr_positional": 3.0, "rr_reversal": 2.0,

    # ADX
    "adx_min_trend": 20,

    # Intraday
    "intraday_min_turnover_cr": 5.0, "intraday_min_atr_pct": 1.5,

    # Relative Strength
    "rs_strong": 2.0, "rs_moderate": 1.0,

    # Structure
    "swing_lookback": 60, "swing_min_move_pct": 3.0,
    "structure_max_score": 20,  # P1: raised 15 -> 20 (structure primary)
    "structure_freshness_days": 15,  # full score if HH/HL within 15 days
    # Structure v5 (mapper upgrades)
    "bos_buffer_pct": 0.15,       # BoS/CHoCH must clear swing level by this %
    "eq_tolerance_pct": 0.1,      # EQH/EQL liquidity tolerance
    "swing_atr_period": 14,       # ATR period for adaptive pivots
    "swing_atr_mult": 1.5,        # swing-layer pivot threshold = k x ATR
    "internal_atr_mult": 1.0,     # internal-layer pivot threshold (more sensitive)

    # Confidence bands (not linear)
    "conf_very_high": 80, "conf_high": 65,
    "conf_moderate": 45, "conf_low": 30,

    # Market regime
    "nifty_trend_period": 20,  # 20-day EMA for Nifty trend
}
