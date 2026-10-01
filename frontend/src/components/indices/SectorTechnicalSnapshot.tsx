import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type { IndexConstituentRow } from "@/types/all-index";
import type { TrendAnalysisResponse, TrendTimeframeResult } from "@/types/trend-analyzer";

function price(value: number | null | undefined): string {
  if (value === null || value === undefined) return "Not established";
  return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function toneForStructure(status: string): BadgeTone {
  if (status === "bullish") return "up";
  if (status === "bearish") return "down";
  if (status === "transitional") return "warning";
  return "dim";
}

function sectorState(analysis: TrendAnalysisResponse): { title: string; detail: string; tone: BadgeTone } {
  const monthly = analysis.timeframes["1m"];
  const weekly = analysis.timeframes["1w"];
  const htf = analysis.top_down_summary.htf_bias.status;
  const nearSupport = [monthly, weekly].some((timeframe) =>
    /support|discount/i.test(timeframe.price_location.status) || /support/i.test(timeframe.sr_proximity.detail)
  );
  const nearResistance = [monthly, weekly].some((timeframe) =>
    /resistance|premium/i.test(timeframe.price_location.status) || /resistance/i.test(timeframe.sr_proximity.detail)
  );

  if (nearSupport && (weekly.timeframe_summary.status === "REVERSAL_WATCH" || weekly.market_structure.status === "transitional")) {
    return {
      title: "Turnaround watch",
      detail: "The sector is near a higher-timeframe support area, but needs a confirmed Weekly reaction before it can be treated as a turnaround.",
      tone: "warning",
    };
  }
  if (htf === "bullish" && ["PULLBACK_WATCH", "BREAKOUT_WATCH", "LONG_SETUP"].includes(weekly.timeframe_summary.status)) {
    return {
      title: "Trend-continuation watch",
      detail: "Higher-timeframe bias is constructive. Use the displayed Weekly zone and constituent evidence to judge whether a pullback or breakout is actually confirming.",
      tone: "up",
    };
  }
  if (nearResistance) {
    return {
      title: "Resistance / extension watch",
      detail: "The sector is near a higher-timeframe resistance or premium area. Watch for either acceptance above it or a rejection before selecting stocks.",
      tone: "warning",
    };
  }
  if (htf === "bearish") {
    return {
      title: "Weak higher-timeframe structure",
      detail: "Monthly and Weekly evidence is not yet constructive. Use the constituent groups for review, not as an entry instruction.",
      tone: "down",
    };
  }
  return {
    title: "Structure building",
    detail: "The sector has no clean higher-timeframe alignment yet. The raw Monthly and Weekly evidence below is kept visible for your own decision.",
    tone: "neutral",
  };
}

function TimeframeZone({ label, timeframe }: { label: string; timeframe: TrendTimeframeResult }) {
  const support = timeframe.sr_proximity.nearest_support;
  const resistance = timeframe.sr_proximity.nearest_resistance;
  return (
    <section className="rounded-xl border p-4" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-semibold" style={{ color: "var(--text-primary)" }}>{label}</h4>
        <Badge tone={toneForStructure(timeframe.market_structure.status)}>{timeframe.market_structure.status}</Badge>
      </div>
      <div className="mt-3 grid grid-cols-2 gap-3 text-sm tabular-nums">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wide" style={{ color: "var(--accent-up-text)" }}>Major support</p>
          <p className="mt-1 font-semibold" style={{ color: "var(--text-primary)" }}>{price(support)}</p>
        </div>
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wide" style={{ color: "var(--down-text)" }}>Major resistance</p>
          <p className="mt-1 font-semibold" style={{ color: "var(--text-primary)" }}>{price(resistance)}</p>
        </div>
      </div>
      <div className="mt-3 space-y-1.5 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
        <p><span className="font-medium" style={{ color: "var(--text-primary)" }}>Location:</span> {timeframe.price_location.detail}</p>
        <p><span className="font-medium" style={{ color: "var(--text-primary)" }}>Structure:</span> {timeframe.market_structure.detail}</p>
        <p><span className="font-medium" style={{ color: "var(--text-primary)" }}>Read:</span> {timeframe.timeframe_summary.detail}</p>
      </div>
    </section>
  );
}

type StockGroup = { title: string; detail: string; tone: BadgeTone; stocks: IndexConstituentRow[] };

function sortByDailyMove(rows: IndexConstituentRow[]): IndexConstituentRow[] {
  return [...rows].sort((a, b) => (b.chg_pct ?? -Infinity) - (a.chg_pct ?? -Infinity)).slice(0, 5);
}

function stockGroups(stocks: IndexConstituentRow[]): StockGroup[] {
  return [
    {
      title: "Trend leaders",
      detail: "Above 50D average with rising OBV.",
      tone: "up",
      stocks: sortByDailyMove(stocks.filter((row) => (row.sma50_pct ?? -Infinity) >= 0 && row.obv_trend === "Rising")),
    },
    {
      title: "Accumulation watch",
      detail: "Rising OBV plus high delivery or bullish OBV divergence.",
      tone: "up",
      stocks: sortByDailyMove(stocks.filter((row) => row.obv_trend === "Rising" && (row.deliv_state === "high" || row.divergence === "BULLISH"))),
    },
    {
      title: "Recovery review",
      detail: "Below 50D average but showing a potential recovery clue.",
      tone: "warning",
      stocks: sortByDailyMove(stocks.filter((row) => (row.sma50_pct ?? Infinity) < 0 && (row.divergence === "BULLISH" || (row.rsi !== null && row.rsi <= 45)))),
    },
    {
      title: "Weak structure",
      detail: "Below 50D average with falling OBV.",
      tone: "down",
      stocks: sortByDailyMove(stocks.filter((row) => (row.sma50_pct ?? Infinity) < 0 && row.obv_trend === "Falling")),
    },
  ];
}

function StockGroupCard({ group, onSelectSymbol }: { group: StockGroup; onSelectSymbol: (row: IndexConstituentRow) => void }) {
  return (
    <section className="rounded-xl border p-4" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="font-semibold" style={{ color: "var(--text-primary)" }}>{group.title}</h4>
        <Badge tone={group.tone}>{group.stocks.length}</Badge>
      </div>
      <p className="mt-1 min-h-10 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{group.detail}</p>
      {group.stocks.length === 0 ? (
        <p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>No current names in this evidence group.</p>
      ) : (
        <div className="mt-3 divide-y" style={{ borderColor: "var(--border-default)" }}>
          {group.stocks.map((stock) => (
            <button
              key={stock.symbol}
              type="button"
              onClick={() => onSelectSymbol(stock)}
              className="flex w-full items-center justify-between gap-2 py-2 text-left text-sm hover:opacity-80 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
              style={{ color: "var(--text-primary)", outlineColor: "var(--accent-up)" }}
            >
              <span className="font-medium">{stock.symbol}</span>
              <span className="text-xs tabular-nums" style={{ color: (stock.chg_pct ?? 0) >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
                {stock.chg_pct === null ? "—" : `${stock.chg_pct >= 0 ? "+" : ""}${stock.chg_pct.toFixed(2)}%`}
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

export function SectorTechnicalSnapshot({
  indexName,
  analysis,
  stocks,
  onSelectSymbol,
}: {
  indexName: string;
  analysis: TrendAnalysisResponse | null;
  stocks: IndexConstituentRow[];
  onSelectSymbol: (row: IndexConstituentRow) => void;
}) {
  if (!analysis) {
    return (
      <GlassCard>
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>Loading Monthly and Weekly sector structure…</p>
      </GlassCard>
    );
  }
  const state = sectorState(analysis);
  const groups = stockGroups(stocks);
  return (
    <>
      <GlassCard>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Sector drill-down</p>
            <h3 className="mt-1 font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>{indexName}</h3>
          </div>
          <Badge tone={state.tone}>{state.title}</Badge>
        </div>
        <p className="mt-3 max-w-4xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>{state.detail}</p>
        <div className="mt-4 grid gap-3 lg:grid-cols-2">
          <TimeframeZone label="Monthly structure" timeframe={analysis.timeframes["1m"]} />
          <TimeframeZone label="Weekly structure" timeframe={analysis.timeframes["1w"]} />
        </div>
      </GlassCard>

      <GlassCard>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Constituent map</p>
            <h3 className="mt-1 font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Where to look inside the sector</h3>
          </div>
          <span className="text-xs" style={{ color: "var(--text-secondary)" }}>{stocks.length} available snapshots</span>
        </div>
        <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {groups.map((group) => <StockGroupCard key={group.title} group={group} onSelectSymbol={onSelectSymbol} />)}
        </div>
        <p className="mt-4 text-xs" style={{ color: "var(--text-secondary)" }}>
          Evidence groups can overlap. They identify what to review in the chart; they are not automatic trade calls.
        </p>
      </GlassCard>
    </>
  );
}
