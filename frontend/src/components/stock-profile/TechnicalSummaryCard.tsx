import type { IntradayActionLevels, TrendInfo, Verdict } from "@/types/stock-profile";

type Arrow = "▲" | "▼" | "→";

function ArrowGlyph({ arrow }: { arrow: Arrow }) {
  const color = arrow === "▲" ? "var(--accent-up-text)" : arrow === "▼" ? "var(--down-text)" : "var(--text-secondary)";
  return (
    <span className="text-sm" style={{ color }}>
      {arrow}
    </span>
  );
}

function Row({ label, value, status, arrow }: { label: string; value: string; status: string; arrow: Arrow }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2.5">
      <div className="min-w-0">
        <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
          {label}
        </div>
        <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
          {value}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
          {status}
        </span>
        <ArrowGlyph arrow={arrow} />
      </div>
    </div>
  );
}

// "Price > SMA20 > SMA50 -> Bullish" — the comparison chain itself, not
// just the conclusion, so the reasoning behind the trend is visible.
function smaRow(label: string, price: number, trend: TrendInfo | null, unavailableNote?: string) {
  const ma20 = trend?.ma20 ?? null;
  const ma50 = trend?.ma50 ?? null;
  if (ma20 === null || ma50 === null) {
    return <Row key={label} label={label} value="—" status={unavailableNote ?? "unavailable"} arrow="→" />;
  }
  const v20 = price > ma20 ? ">" : price < ma20 ? "<" : "=";
  const v50 = ma20 > ma50 ? ">" : ma20 < ma50 ? "<" : "=";
  const chain = `Price ${v20} SMA20 ${v50} SMA50`;
  let status: string;
  let arrow: Arrow;
  if (price > ma20 && ma20 > ma50) {
    status = "Bullish";
    arrow = "▲";
  } else if (price < ma20 && ma20 < ma50) {
    status = "Bearish";
    arrow = "▼";
  } else {
    status = "Mixed";
    arrow = "→";
  }
  return <Row key={label} label={label} value={chain} status={status} arrow={arrow} />;
}

function srRow(label: string, sup: number | null, res: number | null, price: number, unavailableNote?: string) {
  const value = sup !== null && res !== null ? `₹${sup.toFixed(0)} / ₹${res.toFixed(0)}` : "—";
  let status = unavailableNote ?? "—";
  let arrow: Arrow = "→";
  if (sup !== null && res !== null && res !== sup) {
    const position = (price - sup) / (res - sup);
    if (position <= 0.25) {
      status = "Near support";
      arrow = "▲";
    } else if (position >= 0.75) {
      status = "Near resistance";
      arrow = "▼";
    } else {
      status = "Mid-range";
    }
  }
  return <Row key={label} label={label} value={value} status={status} arrow={arrow} />;
}

export function TechnicalSummaryCard({
  verdict,
  price,
  dailyTrend,
  weeklySmaTrend,
  hourlyTrend,
  intradayActionLevels,
}: {
  verdict: Verdict | null;
  price: number;
  dailyTrend: TrendInfo;
  weeklySmaTrend: TrendInfo | null;
  hourlyTrend: TrendInfo | null;
  intradayActionLevels?: IntradayActionLevels;
}) {
  if (!verdict) {
    return (
      <div>
        <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          Technical summary
        </h3>
        <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
          Not enough price history yet for Smart Engine analysis.
        </p>
      </div>
    );
  }

  const { structure, indicators, institutional, action_levels: actionLevels, trend_efficiency: momentum, volatility_regime: volatility } = verdict;
  const structureArrow: Arrow = structure.bias === "BULLISH" ? "▲" : structure.bias === "BEARISH" ? "▼" : "→";

  const rsi = indicators.rsi;
  const rsiArrow: Arrow = rsi === null ? "→" : rsi > 55 ? "▲" : rsi < 45 ? "▼" : "→";
  const rsiStatus = rsi === null ? "unavailable" : rsi >= 70 ? "Overbought" : rsi <= 30 ? "Oversold" : "Neutral";

  const obvTrend = institutional?.obv_trend ?? null;
  const obvArrow: Arrow = obvTrend === "RISING" ? "▲" : obvTrend === "FALLING" ? "▼" : "→";

  const adx = indicators.adx;
  const adxStatus = adx === null ? "unavailable" : adx >= 25 ? "Trending" : "Weak / range-bound";
  const adxArrow: Arrow =
    indicators.di_plus != null && indicators.di_minus != null
      ? indicators.di_plus > indicators.di_minus
        ? "▲"
        : indicators.di_minus > indicators.di_plus
          ? "▼"
          : "→"
      : "→";

  const momentumArrow: Arrow = momentum?.direction === "UP" ? "▲" : momentum?.direction === "DOWN" ? "▼" : "→";
  const volatilityArrow: Arrow = volatility?.regime === "HIGH" || volatility?.regime === "EXTREME" ? "▼" : "→";

  return (
    <div>
      <div className="flex items-center justify-between">
        <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          Technical summary
        </h3>
        <span className="cursor-not-allowed text-xs" style={{ color: "var(--text-secondary)" }} title="Coming soon">
          View details &gt;
        </span>
      </div>

      <div className="mt-2 divide-y">
        <Row label="Market structure" value={structure.structure} status={structure.bias} arrow={structureArrow} />
        <Row label="RSI (14)" value={rsi !== null ? rsi.toFixed(1) : "—"} status={rsiStatus} arrow={rsiArrow} />
        <Row label="OBV" value={obvTrend ?? "—"} status={obvTrend ? obvTrend.toLowerCase() : "unavailable"} arrow={obvArrow} />
        <Row label="ADX (14)" value={adx !== null ? adx.toFixed(1) : "—"} status={adxStatus} arrow={adxArrow} />
        {srRow("S/R Daily", actionLevels?.daily.sup ?? null, actionLevels?.daily.res ?? null, price)}
        {srRow(
          "S/R 1H",
          intradayActionLevels?.h1?.sup ?? null,
          intradayActionLevels?.h1?.res ?? null,
          price,
          "F&O-eligible symbols only"
        )}
        <Row
          label="Trend efficiency"
          value={momentum ? momentum.description : "—"}
          status={momentum ? `${momentum.direction} · ${momentum.grade.replace(/_/g, " ")}` : "unavailable"}
          arrow={momentumArrow}
        />
        <Row
          label="Volatility regime"
          value={volatility ? volatility.suggestion : "—"}
          status={volatility ? `${volatility.regime} · ${volatility.vol_ratio.toFixed(2)}x` : "unavailable"}
          arrow={volatilityArrow}
        />
        {smaRow("Daily SMA", price, dailyTrend)}
        {smaRow("Weekly SMA", price, weeklySmaTrend)}
        {smaRow("1H SMA", price, hourlyTrend, "F&O-eligible symbols only")}
      </div>
    </div>
  );
}
