"""Configurable Hourly Pulse thresholds and display limits."""
PCR_LOW = 0.8
PCR_HIGH = 1.2
VIX_ALERT_PCT = 5.0
MIN_FUTURES_OI = 10_000
MIN_FUTURES_HOUR_VOLUME = 1_000
MIN_FUTURES_PRICE_MOVE_PCT = 0.10
MIN_FUTURES_OI_MOVE_PCT = 0.50
QUOTE_BATCH_SIZE = 100
QUOTE_BATCH_PAUSE_SECONDS = 0.35
QUOTE_MAX_AGE_SECONDS = 120
MIN_BIAS_FACTORS = 3
BIAS_STRONG_SCORE = 4
BIAS_MILD_SCORE = 2
BIAS_WEIGHTS = {"opening_range":1,"hour_breadth":1,"day_breadth":1,
                "pcr":1,"futures":1,"vix":1}
TOP_FUTURES_ROWS = 5
INDEX_FUTURE_NAMES = frozenset(("NIFTY","BANKNIFTY","FINNIFTY","MIDCPNIFTY","NIFTYNXT50"))
POSITION_COLORS = {"Long buildup":"#29D3AF","Short buildup":"#F47784",
                   "Short covering":"#65ACF5","Long unwinding":"#EDA95C","Mixed":"#A7B5C5"}
