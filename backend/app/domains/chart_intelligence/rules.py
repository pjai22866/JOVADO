from dataclasses import dataclass

from app.domains.chart_intelligence.contracts import Timeframe

ENGINE_VERSION = "jovado-chart-foundation-0.1.0"
RULE_VERSION = "trend-structure-foundation-v1"
PROVIDER_POLICY_VERSION = "india-provider-policy-v1"
SWING_WIDTH = 2


@dataclass(frozen=True, slots=True)
class TrendWindow:
    short: int
    long: int
    slope_lag: int

    @property
    def minimum_bars(self) -> int:
        return self.long + self.slope_lag


TREND_WINDOWS: dict[Timeframe, TrendWindow] = {
    Timeframe.MONTHLY: TrendWindow(short=6, long=12, slope_lag=3),
    Timeframe.WEEKLY: TrendWindow(short=13, long=26, slope_lag=4),
    Timeframe.DAILY: TrendWindow(short=20, long=50, slope_lag=5),
    Timeframe.HOURLY: TrendWindow(short=20, long=50, slope_lag=5),
    Timeframe.FIFTEEN_MINUTES: TrendWindow(short=20, long=50, slope_lag=5),
}
