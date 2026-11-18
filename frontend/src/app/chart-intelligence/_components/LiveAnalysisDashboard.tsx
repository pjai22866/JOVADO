"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { analyzeLiveChartIntelligence, getLiveChartCandle, getLiveChartQuote } from "@/lib/api";
import type {
  AdvancedChartIntelligenceReport,
  LevelTimeframe,
  MarketSessionWindow,
  LiveCandlePulse,
  LiveChartQuote,
  LiquiditySweepEvent,
  ProfessionalPriceZone,
  TimeframePriceLevel,
  TimeframeTradePlan,
} from "@/types/chart-intelligence";
import styles from "../chart-intelligence.module.css";
import { LiveMarketPulse } from "./LiveMarketPulse";
import { MarketPlaybookPanel } from "./MarketPlaybookPanel";
import { PullbackStrategyPanel } from "./PullbackStrategyPanel";
import { usePageVisibility } from "@/hooks/usePageVisibility";

const AnalysisCandlestickChart = dynamic(
  () => import("./AnalysisCandlestickChart").then((module) => module.AnalysisCandlestickChart),
  { ssr: false, loading: () => <p className={styles.chartLoading}>Preparing price chart…</p> }
);

const TIMEFRAMES = [
  ["1m", "Monthly"],
  ["1w", "Weekly"],
  ["1d", "Daily"],
  ["1h", "1 Hour"],
  ["15m", "15 Min"],
] as const;

type LegacyTimeframe = (typeof TIMEFRAMES)[number][0];

const FOUNDATION_TIMEFRAME: Record<LegacyTimeframe, "M" | "W" | "D" | "1H" | "15m"> = {
  "1m": "M",
  "1w": "W",
  "1d": "D",
  "1h": "1H",
  "15m": "15m",
};

function formatConfirmedClose(value: string | null | undefined, timeframe: LegacyTimeframe) {
  if (!value) return "No confirmed close";
  const intraday = timeframe === "1h" || timeframe === "15m";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    ...(timeframe === "1w" ? { weekday: "short" as const } : {}),
    ...(intraday ? { hour: "2-digit", minute: "2-digit", hour12: true } : {}),
  }).format(new Date(value));
}

function formatCalendarBoundary(value: string) {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(new Date(`${value}T12:00:00+05:30`));
}

function stateTone(state: string): "positive" | "negative" | "warning" | "neutral" {
  const normalized = state.toUpperCase();
  if (["BEARISH", "FAILED", "SHORT_SETUP", "BREAKDOWN_WATCH", "BROKEN"].some((value) => normalized.includes(value))) return "negative";
  if (["INSUFFICIENT", "UNKNOWN", "NO_TRADE", "NO SETUP", "NOT_READY", "NOT_RECOMMENDED", "WATCH_ONLY", "WATCHING", "ARMED", "WEAKENING"].some((value) => normalized.includes(value))) return "warning";
  if (["BULLISH", "HEALTHY", "READY", "RECOMMENDED", "CONFIRMED", "LONG_SETUP", "BREAKOUT_WATCH", "VERY_STRONG", "STRONG", "VALID", "ACTIVE"].some((value) => normalized.includes(value))) return "positive";
  return "neutral";
}

function StatusPill({ value }: { value: string }) {
  return <span className={styles.statusPill} data-tone={stateTone(value)}>{value.replaceAll("_", " ")}</span>;
}

function TimeframeGlyph({ timeframe }: { timeframe: LegacyTimeframe }) {
  const emphasis = timeframe === "1m" ? 14 : timeframe === "1w" ? 12 : timeframe === "1d" ? 10 : timeframe === "1h" ? 8 : 6;
  return (
    <svg viewBox="0 0 18 18" aria-hidden="true" focusable="false">
      <path d="M3 3v12M9 2v14M15 4v10" />
      <rect x="1.75" y={9 - emphasis / 4} width="2.5" height={emphasis / 2} rx=".6" />
      <rect x="7.75" y={9 - emphasis / 3} width="2.5" height={emphasis / 1.5} rx=".6" />
      <rect x="13.75" y={9 - emphasis / 5} width="2.5" height={emphasis / 2.5} rx=".6" />
    </svg>
  );
}

function valueOrDash(value: number | null | undefined, digits = 2) {
  return value == null ? "—" : value.toLocaleString("en-IN", { maximumFractionDigits: digits });
}

function liveTickerLabel(quote: LiveChartQuote) {
  if (quote.status === "LIVE" && quote.ltp != null) return `₹${valueOrDash(quote.ltp)}`;
  if (quote.status === "CONNECTING") return "Connecting…";
  if (quote.status === "TOKEN_INVALID" || quote.status === "TOKEN_REQUIRED") return "Renew token";
  return "Quote unavailable";
}

type PriceRangeZone = Pick<ProfessionalPriceZone, "lower" | "upper"> | Pick<TimeframePriceLevel, "lower" | "upper">;

function zoneRange(zone: PriceRangeZone | null | undefined) {
  return zone ? `₹${valueOrDash(zone.lower)} – ₹${valueOrDash(zone.upper)}` : "Unavailable";
}

function levelQuality(level: TimeframePriceLevel | null | undefined) {
  if (!level) return "Quality unavailable";
  return `${level.quality_score}/100 · ${level.quality_grade.replaceAll("_", " ")} · ${level.lifecycle.replaceAll("_", " ")}`;
}

function timeframeCode(timeframe: LegacyTimeframe) {
  return timeframe === "1m" ? "1M" : timeframe === "1w" ? "1W" : timeframe === "1d" ? "1D" : timeframe === "1h" ? "1H" : "15m";
}

function tradeReadinessLabel(plan: TimeframeTradePlan | null | undefined) {
  return plan?.trade_readiness ?? "UNAVAILABLE";
}

function decisionState(report: AdvancedChartIntelligenceReport) {
  if (report.trade_map.status === "READY" && ["BUY", "SELL"].includes(report.trade_map.action)) return "CONFIRMED";
  if (["LONG_SETUP", "SHORT_SETUP"].includes(report.top_down_summary.status)) return "ARMED";
  if (["WAIT", "BREAKOUT_WATCH", "BREAKDOWN_WATCH"].includes(report.top_down_summary.status)) return "WATCHING";
  return "NO SETUP";
}

function nextDecisionStep(report: AdvancedChartIntelligenceReport) {
  const plan = report.professional_levels.price_plan;
  const state = decisionState(report);
  if (state === "CONFIRMED") return "All mandatory gates passed. Use only the released entry, invalidation and target shown below.";
  if (plan?.current_test_zone) {
    return `Price is testing ${zoneRange(plan.current_test_zone)}. Wait for a closed-candle rejection or accepted break before acting.`;
  }
  if (plan?.breakout_acceptance != null) {
    return `Breakout route: wait for a close above ₹${valueOrDash(plan.breakout_acceptance)} and a successful retest. Pullback route: wait for a confirmed reaction at execution support.`;
  }
  return "Wait for price to reach an execution zone and print a closed-candle trigger with volume and structure confirmation.";
}

function millisecondsToNextFifteenMinuteClose(session: MarketSessionWindow | null | undefined, now = new Date()) {
  if (!session || session.cas_eligible == null) return null;
  const start = Date.parse(session.opens_at);
  const end = Date.parse(session.continuous_close);
  const current = now.getTime();
  if (!Number.isFinite(start) || !Number.isFinite(end) || current < start || current >= end) return null;
  const interval = 15 * 60_000;
  const next = Math.min(end, start + (Math.floor((current - start) / interval) + 1) * interval);
  return Math.max(1_000, next - current);
}

export function LiveAnalysisDashboard({ symbol }: { symbol: string | null }) {
  const chartPanelRef = useRef<HTMLElement>(null);
  const autoLoadedSymbolRef = useRef<string | null>(null);
  const [report, setReport] = useState<AdvancedChartIntelligenceReport | null>(null);
  const [selectedTimeframe, setSelectedTimeframe] = useState<LegacyTimeframe>("1d");
  const [chartFocusTime, setChartFocusTime] = useState<string | null>(null);
  const [liveQuote, setLiveQuote] = useState<LiveChartQuote>({
    symbol: symbol ?? "",
    status: "CONNECTING",
    message: "Connecting to Upstox live quote…",
  });
  const [liveCandlePulse, setLiveCandlePulse] = useState<LiveCandlePulse | null>(null);
  const [secondsToClose, setSecondsToClose] = useState<number | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [error, setError] = useState("");
  const isPageVisible = usePageVisibility();

  const selected = report?.timeframes[selectedTimeframe];
  const regularSession = report?.foundation.instrument.symbol === symbol ? report.timeframes["15m"].session_context?.current_session : null;
  const lineageByTimeframe = useMemo(
    () => new Map(report?.foundation.lineage.map((item) => [item.timeframe, item]) ?? []),
    [report]
  );
  const runAnalysis = useCallback(async () => {
    if (!symbol) return;
    setState("loading");
    setError("");
    try {
      const next = await analyzeLiveChartIntelligence(symbol);
      setReport(next);
      setState("ready");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Analysis could not be completed.");
      setState("error");
    }
  }, [symbol]);

  useEffect(() => {
    if (!symbol || !isPageVisible || autoLoadedSymbolRef.current === symbol) return;
    autoLoadedSymbolRef.current = symbol;
    void runAnalysis();
  }, [isPageVisible, runAnalysis, symbol]);

  useEffect(() => {
    if (!symbol || !isPageVisible) return;
    let cancelled = false;
    let timeoutId: ReturnType<typeof setTimeout> | null = null;
    const poll = async () => {
      try {
        const quote = await getLiveChartQuote(symbol);
        if (cancelled) return;
        setLiveQuote(quote);
        timeoutId = setTimeout(poll, quote.status === "LIVE" ? 5_000 : 60_000);
      } catch {
        if (cancelled) return;
        setLiveQuote({ symbol, status: "UNAVAILABLE", message: "Live quote could not be reached. Closed-candle analysis is still available." });
        timeoutId = setTimeout(poll, 60_000);
      }
    };
    const handleFocus = () => {
      if (timeoutId) clearTimeout(timeoutId);
      void poll();
    };
    void poll();
    window.addEventListener("focus", handleFocus);
    return () => {
      cancelled = true;
      if (timeoutId) clearTimeout(timeoutId);
      window.removeEventListener("focus", handleFocus);
    };
  }, [isPageVisible, symbol]);

  useEffect(() => {
    if (!symbol || !isPageVisible) return;
    let cancelled = false;
    let timeoutId: ReturnType<typeof setTimeout> | null = null;
    const timeframe = FOUNDATION_TIMEFRAME[selectedTimeframe];
    const poll = async () => {
      try {
        const pulse = await getLiveChartCandle(symbol, timeframe);
        if (cancelled) return;
        setLiveCandlePulse(pulse);
        const marketIsOpen = millisecondsToNextFifteenMinuteClose(regularSession) != null;
        timeoutId = setTimeout(poll, marketIsOpen && pulse.status === "DEVELOPING" ? 15_000 : 60_000);
      } catch {
        if (cancelled) return;
        setLiveCandlePulse({
          schema_version: "research-v2.live-candle.v1",
          symbol,
          timeframe,
          status: "UNAVAILABLE",
          as_of: new Date().toISOString(),
          source: null,
          period: null,
          developing_candle: null,
          quality_flags: ["live_candle_request_failed"],
          message: "Developing candle could not be reached; confirmed chart history remains available.",
        });
        timeoutId = setTimeout(poll, 60_000);
      }
    };
    const handleFocus = () => {
      if (timeoutId) clearTimeout(timeoutId);
      void poll();
    };
    void poll();
    window.addEventListener("focus", handleFocus);
    return () => {
      cancelled = true;
      if (timeoutId) clearTimeout(timeoutId);
      window.removeEventListener("focus", handleFocus);
    };
  }, [isPageVisible, regularSession, selectedTimeframe, symbol]);

  useEffect(() => {
    if (!isPageVisible) return;
    const updateCountdown = () => {
      const milliseconds = millisecondsToNextFifteenMinuteClose(regularSession);
      setSecondsToClose(milliseconds == null ? null : Math.max(0, Math.ceil(milliseconds / 1_000)));
    };
    updateCountdown();
    const intervalId = window.setInterval(updateCountdown, 1_000);
    return () => window.clearInterval(intervalId);
  }, [isPageVisible, regularSession]);

  useEffect(() => {
    if (!symbol || !isPageVisible) return;
    let cancelled = false;
    let timeoutId: ReturnType<typeof setTimeout> | null = null;
    const schedule = () => {
      const milliseconds = millisecondsToNextFifteenMinuteClose(regularSession);
      if (milliseconds == null) return;
      timeoutId = setTimeout(async () => {
        if (cancelled) return;
        await runAnalysis();
        if (!cancelled) schedule();
      }, milliseconds + 5_000);
    };
    schedule();
    return () => {
      cancelled = true;
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, [isPageVisible, regularSession, runAnalysis, symbol]);

  function showTimeframeChart(timeframe: LegacyTimeframe, scrollToChart = true) {
    setChartFocusTime(null);
    setSelectedTimeframe(timeframe);
    if (scrollToChart) requestAnimationFrame(() => chartPanelRef.current?.scrollIntoView({ block: "start" }));
  }

  function openLiquidityEvent(timeframe: LevelTimeframe, event: LiquiditySweepEvent) {
    setSelectedTimeframe(timeframe);
    setChartFocusTime(event.sweep_at);
    requestAnimationFrame(() => chartPanelRef.current?.scrollIntoView({ block: "start", behavior: "smooth" }));
  }

  if (!symbol) {
    return null;
  }

  if (!report) {
    return (
      <section className={styles.runPanel} aria-labelledby="run-analysis-heading">
        <div>
          <p className={styles.sectionKicker}>{state === "error" ? "Analysis needs attention" : "Loading five timeframes"}</p>
          <h2 id="run-analysis-heading" className={styles.selectedSymbol}>{state === "error" ? `Could not analyze ${symbol}` : `Analyzing ${symbol}…`}</h2>
          <p className={styles.sectionDescription}>{state === "error" ? error : "Fetching closed Upstox candles and calculating the complete decision map."}</p>
        </div>
        {state === "error" ? (
          <button className={styles.analyzeButton} type="button" onClick={() => void runAnalysis()}>Try again</button>
        ) : <span className={styles.analysisLoader} role="status" aria-label={`Analyzing ${symbol}`} />}
      </section>
    );
  }

  const daily = report.timeframes["1d"];
  const smart = report.smart_legacy;
  const tradeMap = report.trade_map;
  const levelMap = report.professional_levels;
  const selectedTradePlan = levelMap.timeframe_trade_map?.[selectedTimeframe];
  const selectedSupportZone = selectedTradePlan?.buying_zone;
  const selectedResistanceZone = selectedTradePlan?.resistance_zone;
  const currentDecisionState = decisionState(report);
  const selectedPulse = liveCandlePulse?.timeframe === FOUNDATION_TIMEFRAME[selectedTimeframe]
    ? liveCandlePulse
    : null;
  const developingCandle = selectedPulse?.status === "DEVELOPING"
    ? selectedPulse.developing_candle
    : null;

  return (
    <div className={styles.analysisWorkspace}>
      <LiveMarketPulse
        quote={liveQuote}
        secondsToClose={secondsToClose}
        sessionVerified={(regularSession != null && regularSession.cas_eligible != null) || liveQuote.session_clock_state === "EXPECTED_CLOSED"}
        latestConfirmedAt={levelMap.timeframe_trade_map?.["15m"]?.latest_closed_at ?? null}
        latestConfirmedClose={levelMap.timeframe_trade_map?.["15m"]?.current_price ?? null}
      />
      <section className={styles.actionBoard} aria-labelledby="action-board-heading">
        <div className={styles.actionBoardHeader}>
          <div>
            <p className={styles.sectionKicker}>One decision · closed candles only</p>
            <div className={styles.decisionTitleRow}>
              <h2 id="action-board-heading">{symbol}</h2>
              <div
                className={styles.symbolLiveTicker}
                data-status={liveQuote.status}
                aria-label={
                  liveQuote.status === "LIVE"
                    ? `${symbol} live price ₹${valueOrDash(liveQuote.ltp)}, change ${liveQuote.change_pct == null ? "unavailable" : `${liveQuote.change_pct.toFixed(2)} percent`}`
                    : `${symbol} live price ${liveTickerLabel(liveQuote)}`
                }
              >
                <span className={styles.symbolLiveDot} aria-hidden="true" />
                <span>LIVE</span>
                <strong>{liveTickerLabel(liveQuote)}</strong>
                {liveQuote.status === "LIVE" && liveQuote.change_pct != null && (
                  <small data-tone={liveQuote.change_pct > 0 ? "positive" : liveQuote.change_pct < 0 ? "negative" : "neutral"}>
                    {liveQuote.change_pct >= 0 ? "+" : ""}{liveQuote.change_pct.toFixed(2)}%
                  </small>
                )}
              </div>
              <StatusPill value={currentDecisionState} />
            </div>
            <p className={styles.actionInstruction}>{nextDecisionStep(report)}</p>
          </div>
          <button className={styles.secondaryButton} type="button" onClick={() => void runAnalysis()} disabled={state === "loading"}>
            {state === "loading" ? "Refreshing…" : "Refresh closed candles"}
          </button>
        </div>
        <div className={styles.decisionLevelGrid}>
          <article className={styles.decisionLevelCard} data-role="support">
            <div>
              <span>{timeframeCode(selectedTimeframe)} execution support</span>
              <StatusPill value={selectedSupportZone ? `${selectedSupportZone.quality_grade} · ${selectedSupportZone.lifecycle}` : "Unavailable"} />
            </div>
            <strong>{zoneRange(selectedSupportZone)}</strong>
            <small>{levelQuality(selectedSupportZone)}</small>
            <p>Invalid if a {timeframeCode(selectedTimeframe)} candle closes below <b>{selectedTradePlan?.invalid_below == null ? "—" : `₹${valueOrDash(selectedTradePlan.invalid_below)}`}</b></p>
          </article>
          <div className={styles.decisionPriceCore}>
            <StatusPill value={tradeReadinessLabel(selectedTradePlan)} />
            <strong>₹{valueOrDash(selectedTradePlan?.current_price ?? daily.indicators.price)}</strong>
            <span>{timeframeCode(selectedTimeframe)} timeframe plan</span>
            <small>{selectedTradePlan?.action_text ?? "Timeframe decision data is unavailable."}</small>
          </div>
          <article className={styles.decisionLevelCard} data-role="resistance">
            <div>
              <span>{timeframeCode(selectedTimeframe)} execution resistance</span>
              <StatusPill value={selectedResistanceZone ? `${selectedResistanceZone.quality_grade} · ${selectedResistanceZone.lifecycle}` : "Unavailable"} />
            </div>
            <strong>{zoneRange(selectedResistanceZone)}</strong>
            <small>{levelQuality(selectedResistanceZone)}</small>
            <p>Bullish only if a {timeframeCode(selectedTimeframe)} candle closes above <b>{selectedTradePlan?.bullish_above == null ? "—" : `₹${valueOrDash(selectedTradePlan.bullish_above)}`}</b></p>
          </article>
        </div>
        <div className={styles.decisionEvidenceStrip}>
          <span><small>Required trigger</small><strong>{selectedTradePlan?.trigger_state?.replaceAll("_", " ") ?? "—"}</strong></span>
          <span><small>Invalid below</small><strong>{selectedTradePlan?.invalid_below == null ? "—" : `₹${valueOrDash(selectedTradePlan.invalid_below)}`}</strong></span>
          <span><small>Bullish above</small><strong>{selectedTradePlan?.bullish_above == null ? "—" : `₹${valueOrDash(selectedTradePlan.bullish_above)}`}</strong></span>
          <span><small>Volume confirmation</small><strong>{selectedTradePlan?.relative_volume == null ? "Unavailable" : `${valueOrDash(selectedTradePlan.relative_volume)}× · ${selectedTradePlan.volume_confirmed ? "Passed" : "Pending"}`}</strong></span>
          <span><small>Data through</small><strong>{selectedTradePlan?.latest_closed_at ? formatConfirmedClose(selectedTradePlan.latest_closed_at, selectedTimeframe) : "—"}</strong></span>
        </div>
        {currentDecisionState === "CONFIRMED" ? (
          <dl className={styles.releasedOrderPlan}>
            <div><dt>Released entry</dt><dd>₹{valueOrDash(tradeMap.entry)}</dd></div>
            <div><dt>Stop</dt><dd>₹{valueOrDash(tradeMap.stop)}</dd></div>
            <div><dt>Target</dt><dd>{tradeMap.targets.length ? `₹${tradeMap.targets.map((value) => valueOrDash(value)).join(" / ₹")}` : "—"}</dd></div>
            <div><dt>Risk : reward</dt><dd>{tradeMap.risk_reward == null ? "—" : `1 : ${valueOrDash(tradeMap.risk_reward)}`}</dd></div>
          </dl>
        ) : (
          <p className={styles.ordersLocked}><strong>Order levels locked.</strong> Entry, stop and target appear only after the setup reaches CONFIRMED.</p>
        )}
      </section>

      <PullbackStrategyPanel model={report.market_playbook.pullback_model} />

      {levelMap.timeframe_trade_map && (
        <section className={styles.timeframeTradeMap} aria-labelledby="timeframe-trade-map-heading">
          <div className={styles.timeframeTradeMapHeader}>
            <div>
              <p className={styles.sectionKicker}>One map · every confirmed timeframe</p>
              <h2 id="timeframe-trade-map-heading" className={styles.sectionTitle}>Timeframe trade map</h2>
              <p>Level quality and trade readiness are separate. Select a row to update the execution cards and chart.</p>
            </div>
            <span className={styles.policyLabel}>{levelMap.engine_version}</span>
          </div>
          <div className={styles.timeframeDecisionHeader} aria-hidden="true">
            <span>Timeframe</span><span>Valid buying zone</span><span>Invalid below</span><span>Valid resistance</span><span>Bullish above</span><span>Current action</span>
          </div>
          <div className={styles.timeframeDecisionRows} role="group" aria-label="Select timeframe trade plan">
            {TIMEFRAMES.map(([timeframe]) => {
              const plan = levelMap.timeframe_trade_map?.[timeframe];
              return (
                <button
                  key={timeframe}
                  type="button"
                  className={styles.timeframeDecisionRow}
                  aria-pressed={selectedTimeframe === timeframe}
                  onClick={() => showTimeframeChart(timeframe, false)}
                >
                  <span className={styles.timeframeDecisionCode}>{timeframeCode(timeframe)}</span>
                  <span><i>Valid buying zone</i><b>{zoneRange(plan?.buying_zone)}</b><small>{levelQuality(plan?.buying_zone)}</small></span>
                  <span><i>Invalid below</i><b data-tone="negative">{plan?.invalid_below == null ? "—" : `₹${valueOrDash(plan.invalid_below)}`}</b><small>{timeframeCode(timeframe)} closed candle</small></span>
                  <span><i>Valid resistance</i><b>{zoneRange(plan?.resistance_zone)}</b><small>{levelQuality(plan?.resistance_zone)}</small></span>
                  <span><i>Bullish above</i><b data-tone="warning">{plan?.bullish_above == null ? "—" : `₹${valueOrDash(plan.bullish_above)}`}</b><small>Close + successful retest</small></span>
                  <span><i>Current action</i><StatusPill value={tradeReadinessLabel(plan)} /><small>{plan?.trigger_state?.replaceAll("_", " ") ?? "No timeframe data"}</small></span>
                </button>
              );
            })}
          </div>
          {selectedTradePlan && (
            <>
              <p className={styles.selectedTimeframeInstruction}><strong>{timeframeCode(selectedTimeframe)}:</strong> {selectedTradePlan.action_text}</p>
              <dl className={styles.tradeGateGrid}>
                <div><dt>Required trigger</dt><dd>{selectedTradePlan.trigger_detail ?? "Closed-candle trigger pending"}</dd></div>
                <div><dt>Entry</dt><dd data-tone={selectedTradePlan.entry_state === "READY" ? "positive" : "warning"}>{selectedTradePlan.entry_state ?? "LOCKED"}{selectedTradePlan.entry_reference == null ? "" : ` · ₹${valueOrDash(selectedTradePlan.entry_reference)}`}</dd></div>
                <div><dt>Invalidation</dt><dd>{selectedTradePlan.invalid_below == null ? "Unavailable" : `${timeframeCode(selectedTimeframe)} close below ₹${valueOrDash(selectedTradePlan.invalid_below)} · ATR buffer included`}</dd></div>
                <div><dt>Target</dt><dd>{selectedTradePlan.target_reference == null ? "Unlocks only after entry confirms" : `₹${valueOrDash(selectedTradePlan.target_reference)}`}</dd></div>
                <div><dt>Risk : reward</dt><dd data-tone={selectedTradePlan.risk_reward_passed ? "positive" : "warning"}>{selectedTradePlan.risk_reward == null ? "Pending" : `1 : ${valueOrDash(selectedTradePlan.risk_reward)}`} · minimum 1 : 2</dd></div>
                <div><dt>Volume gate</dt><dd data-tone={selectedTradePlan.volume_confirmed ? "positive" : "warning"}>{selectedTradePlan.relative_volume == null ? "Unavailable" : `${valueOrDash(selectedTradePlan.relative_volume)}× Volume MA20`} · {selectedTradePlan.volume_confirmed ? "passed" : "pending"}</dd></div>
              </dl>
              <p className={styles.tradeGateRule}><strong>Decision rule:</strong> valid level + relevant closed-candle trigger + volume confirmation + trend agreement + acceptable risk:reward. Until every required gate passes, the result remains WATCH ONLY or NOT RECOMMENDED.</p>
              <p className={styles.levelHistoryNote}>The complete structural history stays available in Chart → Levels → All without repeating a second decision box.</p>
            </>
          )}
        </section>
      )}

      <MarketPlaybookPanel
        symbol={symbol}
        selectedTimeframe={selectedTimeframe}
        playbook={report.market_playbook}
        onOpenLiquidityEvent={openLiquidityEvent}
      />

      {selected && (
        <article ref={chartPanelRef} id="selected-timeframe-chart" className={styles.chartPanel}>
          {selected.session_context?.basis === "continuous_session_only" && (
            <p className={styles.chartSessionNote}>
              <strong>Regular trading candles</strong>
              {regularSession && regularSession.cas_eligible != null
                ? ` · Session ends ${new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }).format(new Date(regularSession.continuous_close))} IST.`
                : " · Session reference is incomplete; the countdown is paused."}
              {selected.session_context.excluded_rows.length > 0 && ` ${selected.session_context.excluded_rows.length} late-session records are kept separately from these calculations.`}
              {selected.session_context.quality_flags.includes("cas_membership_unknown_conservative_boundary") && " Some historical session references are unverified."}
            </p>
          )}
          <div id="chart-price-workspace" role="tabpanel" aria-labelledby="chart-timeframe-title">
            <AnalysisCandlestickChart
              key={selectedTimeframe}
              candles={selected.chart}
              label={selectedTimeframe}
              symbol={symbol}
              levelMap={levelMap}
              focusTime={chartFocusTime}
              liquidityEvents={report.market_playbook.liquidity_event_map[selectedTimeframe]?.events ?? []}
              orderBlockPlan={report.market_playbook.order_block_map[selectedTimeframe]}
              developingCandle={developingCandle}
              toolbarLead={(
                <div className={styles.chartToolbarLead}>
                  <div className={styles.chartCompactIdentity}>
                    <div className={styles.chartIdentityTitleRow}>
                      <h2 id="chart-timeframe-title">{TIMEFRAMES.find(([key]) => key === selectedTimeframe)?.[1]} chart</h2>
                      {developingCandle && <span className={styles.developingBadge}>Developing</span>}
                    </div>
                    {developingCandle?.calendar_start_date && developingCandle.calendar_end_date ? (
                      <p>
                        <strong>{formatCalendarBoundary(developingCandle.calendar_start_date)} – {formatCalendarBoundary(developingCandle.calendar_end_date)}</strong>
                        <span> · anchor {formatConfirmedClose(lineageByTimeframe.get(FOUNDATION_TIMEFRAME[selectedTimeframe])?.latest_closed_at, selectedTimeframe)}</span>
                      </p>
                    ) : (
                      <p>Closed through <strong>{formatConfirmedClose(lineageByTimeframe.get(FOUNDATION_TIMEFRAME[selectedTimeframe])?.latest_closed_at, selectedTimeframe)}</strong></p>
                    )}
                  </div>
                  <div className={styles.chartTimeframeRail} role="tablist" aria-label="Select chart timeframe">
                    {TIMEFRAMES.map(([key, name]) => (
                      <button
                        key={key}
                        type="button"
                        role="tab"
                        aria-selected={selectedTimeframe === key}
                        aria-controls="chart-price-workspace"
                        title={`Open ${name} chart`}
                        onClick={() => showTimeframeChart(key, false)}
                      >
                        <TimeframeGlyph timeframe={key} />
                        <span>{key === "1m" ? "1M" : key === "1w" ? "1W" : key === "1d" ? "1D" : key === "1h" ? "1H" : "15m"}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
              toolbarStatus={<StatusPill value={selected.timeframe_summary.status} />}
            />
          </div>
        </article>
      )}

      {selected && (
        <section className={styles.indicatorPanel} aria-labelledby="technical-readings-heading">
          <div className={styles.panelHeading}>
            <div><p className={styles.sectionKicker}>Technical readings</p><h2 id="technical-readings-heading" className={styles.sectionTitle}>Indicators below the chart</h2></div>
            <p className={styles.policyLabel}>{TIMEFRAMES.find(([key]) => key === selectedTimeframe)?.[1]}</p>
          </div>
          <dl className={styles.indicatorList}>
            <div><dt>RSI 14</dt><dd>{valueOrDash(selected.indicators.rsi)}</dd></div>
            <div><dt>ADX 14</dt><dd>{valueOrDash(selected.indicators.directional?.adx)}</dd></div>
            <div><dt>DI direction</dt><dd>{selected.indicators.directional?.direction ?? "—"}</dd></div>
            <div><dt>EMA state</dt><dd>{selected.indicators.ema?.state ?? "—"}</dd></div>
            <div><dt>EMA 20 / 50 / 200</dt><dd>{valueOrDash(selected.indicators.ema?.["20"])} / {valueOrDash(selected.indicators.ema?.["50"])} / {valueOrDash(selected.indicators.ema?.["200"])}</dd></div>
            <div><dt>ATR 14</dt><dd>{valueOrDash(selected.indicators.atr_14, 3)}</dd></div>
            <div><dt>MACD histogram</dt><dd>{valueOrDash(selected.indicators.macd?.histogram, 3)}</dd></div>
            <div><dt>Relative volume</dt><dd>{selected.indicators.relative_volume == null ? "—" : `${valueOrDash(selected.indicators.relative_volume, 3)}×`}</dd></div>
            <div><dt>OBV</dt><dd>{selected.indicators.obv?.state ?? "—"}</dd></div>
          </dl>
        </section>
      )}

      {selected && (
        <section className={styles.criteriaPanel} aria-labelledby="criteria-heading">
          <div className={styles.panelHeading}><div><p className={styles.sectionKicker}>Auditable evidence</p><h2 id="criteria-heading" className={styles.sectionTitle}>Criteria details</h2></div></div>
          <div className={styles.criteriaGrid}>
            {[
              ["Market structure", selected.market_structure], ["Support / resistance", selected.sr_proximity],
              ["Consolidation", selected.consolidation], ["Volume", selected.volume], ["ADX", selected.adx],
              ["RSI room", selected.rsi_room], ["Velocity", selected.velocity], ["Price location", selected.price_location],
              ["Order blocks", selected.order_blocks], ["Liquidity sweeps", selected.liquidity_sweeps],
              ["Premium / discount", selected.premium_discount],
            ].map(([label, criterion]) => {
              const item = criterion as typeof selected.market_structure;
              return <article key={label as string} className={styles.criterionCard}><div><h3>{label as string}</h3><StatusPill value={item.status} /></div><p>{item.detail}</p><small>Confidence: {item.confidence}</small></article>;
            })}
          </div>
        </section>
      )}

      <details className={styles.diagnosticsDisclosure}>
        <summary><span>Legacy &amp; data diagnostics</span><small>Compatibility score and missing supplemental inputs</small></summary>
        <section className={styles.bottomGrid}>
          <article className={styles.criteriaPanel}>
            <p className={styles.sectionKicker}>Legacy Smart Engine</p>
            <div className={styles.inlineTitle}><h2 className={styles.sectionTitle}>{smart.signal ?? "Unavailable"} · {smart.confidence ?? "—"}%</h2><StatusPill value={String(smart.input_status ?? "partial")} /></div>
            <p className={styles.sectionDescription}>Copied Quantora evidence for comparison only. The Action Board remains the final decision surface.</p>
            <ul className={styles.flagList}>{(smart.green_flags ?? []).slice(0, 5).map((flag) => <li key={flag}>{flag}</li>)}</ul>
            <ul className={styles.flagList} data-tone="negative">{(smart.red_flags ?? []).slice(0, 5).map((flag) => <li key={flag}>{flag}</li>)}</ul>
          </article>
          <article className={styles.criteriaPanel}>
            <p className={styles.sectionKicker}>Supplemental data</p>
            <h2 className={styles.sectionTitle}>Availability gate</h2>
            <div className={styles.supplementalList}>
              {Object.entries(report.supplemental).map(([name, item]) => <div key={name}><span>{name.replaceAll("_", " ")}</span><StatusPill value={item.status} /><small>{item.reason.replaceAll("_", " ")}</small></div>)}
            </div>
          </article>
        </section>
      </details>

      <p className={styles.disclaimer}>Decision support only. TradON does not place orders. Verify levels and risk before acting.</p>
    </div>
  );
}
