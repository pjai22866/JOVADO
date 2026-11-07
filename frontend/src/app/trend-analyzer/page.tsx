"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import { QuickLookChart } from "@/components/indices/QuickLookChart";
import { TrendAnalyzerGrid } from "@/components/trend-analyzer/TrendAnalyzerGrid";
import { TopDownSummaryBanner } from "@/components/trend-analyzer/TopDownSummaryBanner";
import { SimpleSupportResistance } from "@/components/trend-analyzer/SimpleSupportResistance";
import { HistoricalValidationCard } from "@/components/trend-analyzer/HistoricalValidationCard";
import { MultiTimeframeContextMatrix } from "@/components/trend-analyzer/MultiTimeframeContextMatrix";
import { UnifiedTechnicalChart } from "@/components/trend-analyzer/UnifiedTechnicalChart";
import {
  CanonicalCoveragePanel,
  CanonicalLevelSummary,
  CanonicalSetupPanel,
  CanonicalTechnicalGrid,
  PossibleSetupGuidance,
  canonicalChartLevels,
} from "@/components/trend-analyzer/CanonicalTechnicalWorkspace";
import { GlassCard } from "@/components/ui/GlassCard";
import {
  ApiError,
  getIndexOverview,
  getIndexTrendAnalysis,
  getStockProfileOverview,
  getTrendAnalysis,
  getSymbolResearchReport,
  type IndexValue,
} from "@/lib/api";
import type { QuicklookTimeframe } from "@/types/all-index";
import type { StockProfileOverview } from "@/types/stock-profile";
import type { TrendAnalysisResponse, TrendTimeframe } from "@/types/trend-analyzer";
import type { ResearchTimeframe, SymbolResearchResponse } from "@/types/research-v2";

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
  const router = useRouter();
  const [chartTimeframe, setChartTimeframe] = useState<ResearchTimeframe>("D");
  const [symbol, setSymbol] = useState<string | null>(null);
  const [market, setMarket] = useState<Market>("stock");
  const [overview, setOverview] = useState<StockProfileOverview | IndexValue | null>(null);
  const [legacyData, setLegacyData] = useState<TrendAnalysisResponse | null>(null);
  const [canonicalData, setCanonicalData] = useState<SymbolResearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSelect = useCallback((picked: string, type: Market) => {
    setChartTimeframe("D");
    setSymbol(picked);
    setMarket(type);
    setOverview(null);
    setLegacyData(null);
    setCanonicalData(null);
    setError(null);
    setLoading(true);
    router.replace(`/trend-analyzer?symbol=${encodeURIComponent(picked)}${type === "index" ? "&market=index" : ""}`, { scroll: false });
    if (type === "index") {
      Promise.all([getIndexTrendAnalysis(picked), getIndexOverview(picked)])
        .then(([trend, ov]) => {
          setLegacyData(trend);
          setOverview(ov);
          setLoading(false);
        })
        .catch((e) => {
          setError(e instanceof ApiError ? e.message : "Couldn't load index analysis.");
          setLoading(false);
        });
      return;
    }

    Promise.allSettled([getSymbolResearchReport(picked), getStockProfileOverview(picked)])
      .then(async ([researchResult, overviewResult]) => {
        if (overviewResult.status === "fulfilled") setOverview(overviewResult.value);
        if (researchResult.status === "fulfilled") {
          setCanonicalData(researchResult.value);
          setLoading(false);
          return;
        }

        // A scanner can legitimately match a stock from JOVADO's saved
        // bhavcopy before the live instrument provider resolves that symbol.
        // In that case, opening the setup must still be useful: show the
        // established local analysis rather than a dead-end error page.
        try {
          const localTrend = await getTrendAnalysis(picked);
          setLegacyData(localTrend);
          setError(null);
        } catch {
          const cause = researchResult.reason;
          setError(cause instanceof ApiError ? cause.message : "Couldn't load technical analysis.");
        } finally {
          setLoading(false);
        }
      });
  }, [router]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const requestedSymbol = params.get("symbol")?.trim().toUpperCase();
    if (!requestedSymbol) return;
    const requestedMarket: Market = params.get("market") === "index" ? "index" : "stock";
    const timer = window.setTimeout(() => handleSelect(requestedSymbol, requestedMarket), 0);
    return () => window.clearTimeout(timer);
  }, [handleSelect]);

  const header = deriveHeader(overview, market) ?? (market === "stock" && canonicalData
    ? {
        name: canonicalData.report.symbol,
        close: canonicalData.report.reports.support_resistance.spot === null
          ? null
          : Number(canonicalData.report.reports.support_resistance.spot),
        chgPct: null,
        statLabel: "Confirmed",
        statValue: canonicalData.report.reports.support_resistance.spot_timeframe ?? "—",
      }
    : market === "stock" && legacyData && symbol
      ? {
          name: symbol,
          close: null,
          chgPct: null,
          statLabel: "Data",
          statValue: "Saved candles",
        }
    : null);
  const srLevels = market === "stock" && canonicalData
    ? canonicalChartLevels(canonicalData.report)
    : buildSrLevels(legacyData);

  return (
    <div className="mx-auto max-w-[1800px] space-y-6 px-6 py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-3">
          <h1 className="font-[family-name:var(--font-heading)] text-2xl font-bold" style={{ color: "var(--text-primary)" }}>
            Technical Analyzer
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
        <div className="flex flex-wrap items-center gap-2">
          {market === "stock" && header && (
            <Link
              href={`/research/stock-profile/${encodeURIComponent(header.name)}`}
              className="inline-flex min-h-10 items-center rounded-full border px-3.5 py-2 text-xs font-semibold"
              style={{ borderColor: "var(--border)", color: "var(--accent-up-text)" }}
            >
              Research workspace ↗
            </Link>
          )}
          <SymbolSearch onSelect={handleSelect} scope="all" showLabel />
        </div>
      </div>

      {!symbol && (
        <GlassCard className="max-w-3xl p-5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Start here</p>
          <h2 className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>Search a stock or index</h2>
          <p className="mt-2 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Choose a symbol above to see its monthly, weekly, daily, hourly and 15-minute support and resistance zones together.</p>
          <div className="mt-4 grid gap-3 text-xs sm:grid-cols-3">
            <div><strong style={{ color: "var(--text-primary)" }}>1. Search</strong><p className="mt-1" style={{ color: "var(--text-secondary)" }}>Type the symbol or company name.</p></div>
            <div><strong style={{ color: "var(--text-primary)" }}>2. Select</strong><p className="mt-1" style={{ color: "var(--text-secondary)" }}>Pick the matching stock or index.</p></div>
            <div><strong style={{ color: "var(--text-primary)" }}>3. Observe</strong><p className="mt-1" style={{ color: "var(--text-secondary)" }}>Compare the zones and watch how price reacts at the next test.</p></div>
          </div>
        </GlassCard>
      )}

      {loading && (
        <div aria-busy="true" aria-live="polite" className="space-y-4">
          <span className="sr-only">Loading technical analysis.</span>
          <div className="animate-pulse rounded-2xl" style={{ height: 340, backgroundColor: "var(--surface)" }} />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="animate-pulse rounded-2xl" style={{ height: 260, backgroundColor: "var(--surface)" }} />
            ))}
          </div>
        </div>
      )}

      {error && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3" style={{ borderColor: "var(--down)", backgroundColor: "var(--down-tint-bg)" }}>
          <p className="text-sm" style={{ color: "var(--down-text)" }}>{error}</p>
          {symbol && (
            <button type="button" onClick={() => handleSelect(symbol, market)} className="rounded-full border px-4 py-2 text-xs font-semibold" style={{ borderColor: "var(--down)", color: "var(--text-primary)" }}>
              Try again
            </button>
          )}
        </div>
      )}

      {market === "stock" && canonicalData && header && !loading && (
        <>
          <SimpleSupportResistance report={canonicalData.report} onViewChart={(timeframe) => { setChartTimeframe(timeframe); document.getElementById("timeframe-chart")?.scrollIntoView({ block: "start" }); }} />
          <UnifiedTechnicalChart simpleZones key={symbol} response={canonicalData} selectedTimeframe={chartTimeframe} onTimeframeChange={setChartTimeframe} />
          <details className="rounded-2xl border px-5 py-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
            <summary className="cursor-pointer text-sm font-semibold">Advanced structure &amp; paper plans · separate method</summary>
            <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>These existing strategy studies use structural levels. They do not generate the simple zones shown above.</p>
            <div className="mt-4 space-y-4">
          <CanonicalTechnicalGrid report={canonicalData.report} />
          <CanonicalLevelSummary report={canonicalData.report} />
          <details className="rounded-2xl border px-5 py-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
            <summary className="cursor-pointer text-sm font-semibold" style={{ color: "var(--text-primary)" }}>Timeframe evidence and confirmation gates</summary>
            <div className="mt-4"><MultiTimeframeContextMatrix context={canonicalData.report.reports.multi_timeframe_context} /></div>
          </details>
          <details className="rounded-2xl border px-5 py-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
            <summary className="cursor-pointer text-sm font-semibold" style={{ color: "var(--text-primary)" }}>Primary pullback setup · entry, stop-loss & target</summary>
            <div className="mt-4"><CanonicalSetupPanel report={canonicalData.report} /></div>
          </details>
          <PossibleSetupGuidance report={canonicalData.report} />
          <HistoricalValidationCard validations={canonicalData.historical_validation} execution={canonicalData.execution_history} />
            </div>
          </details>
          <details className="rounded-2xl border px-5 py-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
            <summary className="cursor-pointer text-sm font-semibold" style={{ color: "var(--text-primary)" }}>Data coverage & availability</summary>
            <div className="mt-4"><CanonicalCoveragePanel report={canonicalData.report} /></div>
          </details>
        </>
      )}

      {market === "index" && legacyData && header && !loading && (
        <>
          <TopDownSummaryBanner summary={legacyData.top_down_summary} />
          <GlassCard>
            <QuickLookChart kind={market} name={header.name} statLabel={header.statLabel} statValue={header.statValue} srLevels={srLevels} />
          </GlassCard>
          <TrendAnalyzerGrid data={legacyData} />
        </>
      )}

      {market === "stock" && legacyData && header && !loading && (
        <GlassCard className="!p-4">
          <p role="status" className="text-sm" style={{ color: "var(--text-secondary)" }}>Support and resistance zones are unavailable for this symbol. Retry when confirmed history is available.</p>
        </GlassCard>
      )}
    </div>
  );
}
