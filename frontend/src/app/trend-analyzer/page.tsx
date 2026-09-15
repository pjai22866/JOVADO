"use client";

import { useCallback, useEffect, useState } from "react";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import { QuickLookChart } from "@/components/indices/QuickLookChart";
import { TrendAnalyzerGrid } from "@/components/trend-analyzer/TrendAnalyzerGrid";
import { TopDownSummaryBanner } from "@/components/trend-analyzer/TopDownSummaryBanner";
import { GlassCard } from "@/components/ui/GlassCard";
import {
  ApiError,
  getIndexOverview,
  getIndexTrendAnalysis,
  getStockProfileOverview,
  getTrendAnalysis,
  type IndexValue,
} from "@/lib/api";
import type { QuicklookTimeframe } from "@/types/all-index";
import type { StockProfileOverview } from "@/types/stock-profile";
import type { TrendAnalysisResponse, TrendTimeframe } from "@/types/trend-analyzer";

// QuickLookChart's own candle sizes now match Trend Analyzer's own
// timeframes 1:1 (15m/1h/1d/1w/1m -- "5m" was replaced by "15m" as the
// exposed QuickLookChart size, 2026-08-22, specifically so the two line
// up), so every timeframe gets its S/R levels, no exclusion needed.
const TREND_TIMEFRAMES: TrendTimeframe[] = ["15m", "1h", "1d", "1w", "1m"];

function buildSrLevels(
  data: TrendAnalysisResponse | null
): Partial<Record<QuicklookTimeframe, { support: { price: number; confluent: boolean }[]; resistance: { price: number; confluent: boolean }[] }>> | undefined {
  if (!data) return undefined;
  const map: Partial<Record<QuicklookTimeframe, { support: { price: number; confluent: boolean }[]; resistance: { price: number; confluent: boolean }[] }>> = {};
  for (const tf of TREND_TIMEFRAMES) {
    const sr = data.timeframes[tf].sr_proximity;
    // support_levels/resistance_levels are absent entirely on the
    // insufficient-data branch (e.g. Upstox not_connected for this
    // timeframe) -- trend_analyzer.py's early return there is
    // deliberately minimal (status/detail/confidence only), so this
    // guards against exactly that rather than assuming every timeframe
    // has real zones (bug found live: DCAL's 15m/1h were not_connected
    // while 1d/1w/1m had real data, crashing this unconditional .map()).
    map[tf] = {
      support: (sr.support_levels ?? []).map((l) => ({ price: l.price, confluent: l.confluent })),
      resistance: (sr.resistance_levels ?? []).map((l) => ({ price: l.price, confluent: l.confluent })),
    };
  }
  return map;
}

type Market = "stock" | "index";

// Index scope (2026-08-22): overview shape differs by market (IndexValue
// has no prev_close the way StockProfileOverview does -- indices don't
// carry one from get_live_index_values()), so the header/stat-corner
// fields are derived here once rather than casting inline at each call
// site. Category fills the QuickLookChart stat corner for an index
// instead of a fabricated/approximated prev_close.
function deriveHeader(overview: StockProfileOverview | IndexValue | null, market: Market) {
  if (!overview) return null;
  if (market === "index") {
    const idx = overview as IndexValue;
    return {
      name: idx.index_name,
      close: idx.value,
      chgPct: idx.chg_pct,
      statLabel: "Category",
      statValue: idx.category ?? "—",
    };
  }
  const stock = overview as StockProfileOverview;
  return {
    name: stock.symbol,
    close: stock.price.close,
    chgPct: stock.price.change_pct,
    statLabel: "Prev Close",
    statValue: stock.price.prev_close !== null ? stock.price.prev_close.toFixed(2) : "—",
  };
}

export default function TrendAnalyzerPage() {
  const [symbol, setSymbol] = useState<string | null>(null);
  const [market, setMarket] = useState<Market>("stock");
  const [overview, setOverview] = useState<StockProfileOverview | IndexValue | null>(null);
  const [data, setData] = useState<TrendAnalysisResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSelect = useCallback((picked: string, type: Market) => {
    setSymbol(picked);
    setMarket(type);
    setOverview(null);
    setData(null);
    setError(null);
    setLoading(true);
    const trendFetch = type === "index" ? getIndexTrendAnalysis(picked) : getTrendAnalysis(picked);
    const overviewFetch = type === "index" ? getIndexOverview(picked) : getStockProfileOverview(picked);
    Promise.all([trendFetch, overviewFetch])
      .then(([trend, ov]) => {
        setData(trend);
        setOverview(ov);
        setLoading(false);
      })
      .catch((e) => {
        setError(e instanceof ApiError ? e.message : "Couldn't load trend analysis.");
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    const requestedSymbol = new URLSearchParams(window.location.search).get("symbol")?.trim().toUpperCase();
    if (!requestedSymbol) return;
    const timer = window.setTimeout(() => handleSelect(requestedSymbol, "stock"), 0);
    return () => window.clearTimeout(timer);
  }, [handleSelect]);

  const header = deriveHeader(overview, market);
  const srLevels = buildSrLevels(data);

  return (
    <div className="mx-auto max-w-[1800px] space-y-6 px-6 py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-3">
          <h1 className="font-[family-name:var(--font-heading)] text-2xl font-bold" style={{ color: "var(--text-primary)" }}>
            Trend Analyzer
          </h1>
          {header && (
            <div className="flex items-baseline gap-2">
              <span className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
                {header.name}
              </span>
              {header.close !== null && (
                <span className="text-lg tabular-nums" style={{ color: "var(--text-primary)" }}>
                  {header.close.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                </span>
              )}
              {header.chgPct !== null && (
                <span className="text-sm tabular-nums" style={{ color: header.chgPct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
                  {header.chgPct >= 0 ? "+" : ""}
                  {header.chgPct.toFixed(2)}%
                </span>
              )}
            </div>
          )}
        </div>
        <SymbolSearch onSelect={handleSelect} scope="all" />
      </div>

      {!symbol && (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          Search a stock or index to see its 15m / 1H / 1D / 1W / 1M trend status.
        </p>
      )}

      {loading && (
        <>
          <div className="animate-pulse rounded-2xl" style={{ height: 340, backgroundColor: "var(--surface)" }} />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="animate-pulse rounded-2xl" style={{ height: 260, backgroundColor: "var(--surface)" }} />
            ))}
          </div>
        </>
      )}

      {error && (
        <p className="text-sm" style={{ color: "var(--down-text)" }}>
          {error}
        </p>
      )}

      {data && header && !loading && (
        <>
          <TopDownSummaryBanner summary={data.top_down_summary} />
          <GlassCard>
            <QuickLookChart kind={market} name={header.name} statLabel={header.statLabel} statValue={header.statValue} srLevels={srLevels} />
          </GlassCard>
          <TrendAnalyzerGrid data={data} />
        </>
      )}
    </div>
  );
}
