"use client";

import { useEffect, useRef, useState } from "react";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
} from "lightweight-charts";
import { researchPaneLayout } from "@/lib/research-chart-layout";
import { formatDisplayDate } from "@/lib/date-format";
import { getStockProfileChart } from "@/lib/api";
import { ComparisonPane } from "./ComparisonPane";
import { IndicatorCheckbox } from "@/components/ui/IndicatorCheckbox";
import { DrawingToolbar } from "@/components/charts/DrawingToolbar";
import { DrawingPersistenceStatus } from "@/components/charts/DrawingPersistenceStatus";
import { useDrawingTools } from "@/components/charts/useDrawingTools";
import type { ChartBar, ChartJumpTarget, ChartTimeframe } from "@/types/stock-profile";
import type { CanonicalChartSeries } from "@/lib/research-v2-adapter";
import type { RelativeStrengthReport } from "@/types/research-v2";

const TIMEFRAMES: { value: ChartTimeframe; label: string }[] = [
  { value: "1d", label: "1D" },
  { value: "1w", label: "1W" },
  { value: "1m", label: "1M" },
  { value: "15m", label: "15m" },
  { value: "1h", label: "1H" },
];

type OverlayKey = "ema_9" | "ema_20" | "ema_50" | "ema_200" | "vwap" | "bb";

const OVERLAY_TOGGLES: { key: OverlayKey; label: string }[] = [
  { key: "ema_9", label: "EMA 9" },
  { key: "ema_20", label: "EMA 20" },
  { key: "ema_50", label: "EMA 50" },
  { key: "ema_200", label: "EMA 200" },
  { key: "vwap", label: "VWAP" },
  { key: "bb", label: "Bollinger" },
];

const CHART_PREFERENCES_KEY = "jovado:stock-profile-chart-preferences:v1";

function readThemeColors() {
  const style = getComputedStyle(document.documentElement);
  const v = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    text: v("--text-secondary", "#5B8B82"),
    border: v("--border", "#14342E"),
    up: v("--accent-up", "#34E6B8"),
    down: v("--down", "#F87171"),
    accentPeak: v("--accent-peak", "#5CFFDA"),
    accent: v("--accent", "#0F766E"),
    rsi: v("--chart-rsi", "#2563EB"),
    rsiBand: v("--chart-rsi-upper", "#94A3B8"),
    relativeStrength: v("--chart-ema50", "#A78BFA"),
    volumeUp: v("--chart-volume-up", "#22D3EE"),
    volumeDown: v("--chart-volume-down", "#FB923C"),
    volumeAverage: v("--chart-volume-ma", "#E2E8F0"),
    // Dimmer than accentPeak (vwap) and distinct from accent (ema_20) so
    // a fast 9-period EMA doesn't visually collide with either.
    ema9: "color-mix(in srgb, var(--accent-peak) 50%, var(--text-secondary))",
  };
}

function toggleButtonStyle(active: boolean, disabled = false) {
  return {
    backgroundColor: active ? "var(--accent-dim)" : "transparent",
    color: active ? "var(--accent-up-text)" : "var(--text-secondary)",
    opacity: disabled ? 0.4 : 1,
    cursor: disabled ? "not-allowed" : "pointer",
  };
}

export function PriceChart({
  symbol,
  hasIntraday,
  jumpTarget,
  onExitComparison,
  initialSeries,
  relativeStrength,
  expectedDailySession,
  stretch = false,
}: {
  symbol: string;
  hasIntraday: boolean;
  jumpTarget?: ChartJumpTarget | null;
  onExitComparison?: () => void;
  initialSeries?: CanonicalChartSeries;
  relativeStrength?: RelativeStrengthReport | null;
  expectedDailySession?: string | null;
  stretch?: boolean;
}) {
  const wrapperRef = useRef<HTMLDivElement>(null);
  const fullscreenButtonRef = useRef<HTMLButtonElement>(null);
  const fallbackFullscreen = useRef(false);
  const [expanded, setExpanded] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candlesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const rsiRef = useRef<ISeriesApi<"Line"> | null>(null);
  const volumeRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const overlayRefs = useRef<Partial<Record<string, ISeriesApi<"Line">>>>({});

  // A historical match is always rendered on the daily chart. Keep the
  // user's selected timeframe separately so entering comparison mode does
  // not mutate preferences or trigger a state-update render loop.
  const [preferredTimeframe, setTimeframe] = useState<ChartTimeframe>("1d");
  const timeframe: ChartTimeframe = jumpTarget ? "1d" : preferredTimeframe;
  const [fetched, setFetched] = useState<{ key: string; bars: ChartBar[] | null; error: string | null }>({ key: "", bars: null, error: null });
  const [showRsi, setShowRsi] = useState(true);
  const [showRelativeStrength, setShowRelativeStrength] = useState(false);
  const [benchmarkKey, setBenchmarkKey] = useState<"market" | "sector">("market");
  const [overlays, setOverlays] = useState<Record<OverlayKey, boolean>>({
    ema_9: false,
    ema_20: false,
    ema_50: false,
    ema_200: false,
    vwap: false,
    bb: false,
  });
  // Index into `bars` of the crosshair-hovered candle, for the OHLC
  // corner overlay; null means "not hovering" -> show the latest bar.
  const [hoverLogical, setHoverLogical] = useState<number | null>(null);

  const [indicatorsOpen, setIndicatorsOpen] = useState(false);
  const indicatorsRef = useRef<HTMLDivElement>(null);
  const [preferencesReady, setPreferencesReady] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      try {
        const saved = window.localStorage.getItem(CHART_PREFERENCES_KEY);
        if (saved) {
          const parsed = JSON.parse(saved) as {
            timeframe?: ChartTimeframe;
            showRsi?: boolean;
            overlays?: Partial<Record<OverlayKey, boolean>>;
          };
          if (TIMEFRAMES.some((item) => item.value === parsed.timeframe)) setTimeframe(parsed.timeframe!);
          if (typeof parsed.showRsi === "boolean") setShowRsi(parsed.showRsi);
          if (parsed.overlays) setOverlays((current) => ({ ...current, ...parsed.overlays }));
        }
      } catch {
        // Invalid browser-local data falls back to the safe defaults; the
        // next valid preference change replaces it.
      } finally {
        setPreferencesReady(true);
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!preferencesReady) return;
    window.localStorage.setItem(CHART_PREFERENCES_KEY, JSON.stringify({ timeframe: preferredTimeframe, showRsi, overlays }));
  }, [preferencesReady, preferredTimeframe, showRsi, overlays]);

  // Mirrors of chartRef/candlesRef as state, purely so useDrawingTools'
  // effect re-runs once they're actually created -- refs alone don't
  // trigger a re-render when set inside the chart-init effect below.
  const [chartApi, setChartApi] = useState<IChartApi | null>(null);
  const [seriesApi, setSeriesApi] = useState<ISeriesApi<"Candlestick"> | null>(null);
  const [drawingContainer, setDrawingContainer] = useState<HTMLDivElement | null>(null);
  const { activeTool, setActiveTool, selectedId, deleteSelected, persistence } = useDrawingTools({
    chart: chartApi,
    series: seriesApi,
    container: drawingContainer,
    symbol,
    timeframe,
    chartContext: "stock_profile",
    timeEncoding: timeframe === "15m" || timeframe === "1h" ? "timestamp" : "business-day",
  });

  useEffect(() => {
    if (!indicatorsOpen) return;
    function handleClickOutside(e: MouseEvent) {
      if (indicatorsRef.current && !indicatorsRef.current.contains(e.target as Node)) {
        setIndicatorsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [indicatorsOpen]);

  // Guards against a slow, now-superseded request overwriting fresher
  // state — compared inside the .then/.catch, not set synchronously at
  // the top of the effect (old chart just stays visible until the new
  // one is ready, no flash back to the loading skeleton on every toggle).
  const requestKeyRef = useRef("");
  const requestKey = `${symbol}:${timeframe}`;
  const seededBars = initialSeries?.[timeframe];

  useEffect(() => {
    const key = requestKey;
    requestKeyRef.current = key;
    if (seededBars) return;
    getStockProfileChart(symbol, timeframe)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setFetched({ key, bars: res.series, error: null });
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setFetched({ key, bars: null, error: e instanceof Error ? e.message : "Couldn't load chart data." });
      });
  }, [requestKey, seededBars, symbol, timeframe]);

  const bars = seededBars ?? (fetched.key === requestKey ? fetched.bars : null);
  const error = seededBars ? null : fetched.key === requestKey ? fetched.error : null;

  // Matches are computed from daily data only — weekly/monthly/intraday
  // resampling could shift or lack the exact matched date. `timeframe` is
  // derived above while a comparison is active, leaving the saved choice
  // untouched for when the user exits comparison mode.

  const selectedBenchmark = relativeStrength?.[benchmarkKey];
  const benchmarkLabel = benchmarkKey === "market" ? "Nifty 50" : selectedBenchmark?.benchmark_symbol ?? "Sector Index";
  const relativeFrame = selectedBenchmark?.timeframes.find((frame) => frame.timeframe === "D");
  const relativeLine = showRelativeStrength && timeframe === "1d" && !jumpTarget && relativeFrame?.status === "READY"
    ? relativeFrame.daily_line
    : undefined;
  const latestRelativePoint = relativeLine?.at(-1);
  const relativeIsStale = latestRelativePoint && expectedDailySession && latestRelativePoint.date < expectedDailySession;
  const relativeStatus = timeframe !== "1d"
    ? "Relative Strength is available on the daily chart."
    : relativeFrame?.quality_flags.includes("latest_daily_closes_unaligned")
      ? "Awaiting matching confirmed closes for the latest session."
      : relativeFrame?.reason ?? `Confirmed daily data unavailable for ${benchmarkLabel}.`;

  // Create panes in display order so optional indicators never leave gaps.
  // Sparse pane indices are clamped by lightweight-charts, so calculate
  // contiguous indices before creating series (including when RSI is off).
  useEffect(() => {
    if (!containerRef.current || !bars || bars.length === 0) return;

    const colors = readThemeColors();
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "transparent" }, textColor: colors.text, panes: { separatorColor: colors.border } },
      grid: { vertLines: { color: colors.border }, horzLines: { color: colors.border } },
      rightPriceScale: { borderColor: colors.border, scaleMargins: { top: 0.06, bottom: 0.035 } },
      timeScale: { borderColor: colors.border },
      autoSize: true,
    });
    chartRef.current = chart;

    const candles = chart.addSeries(
      CandlestickSeries,
      {
        upColor: colors.up,
        downColor: colors.down,
        borderVisible: false,
        wickUpColor: colors.up,
        wickDownColor: colors.down,
      },
      0
    );
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    candles.setData(bars.map((b) => ({ time: b.date, open: b.open, high: b.high, low: b.low, close: b.close })) as any);
    candlesRef.current = candles;
    volumeRef.current = null;
    overlayRefs.current = {};
    setChartApi(chart);
    setSeriesApi(candles);
    setDrawingContainer(containerRef.current);

    const hasVolume = bars.some((b) => b.volume !== null);
    const paneLayout = researchPaneLayout(hasVolume, showRsi, Boolean(relativeLine?.length));
    if (hasVolume) {
      const volumePaneIndex = paneLayout.volume!;
      const volumeSeries = chart.addSeries(
        HistogramSeries,
        { color: colors.up, priceLineVisible: false, lastValueVisible: true, title: "VOLUME" },
        volumePaneIndex,
      );
      volumeSeries.setData(
        bars
          .filter((b) => b.volume !== null)
          .map((b) => ({
            time: b.date,
            value: b.volume as number,
            color: b.close >= b.open ? colors.volumeUp : colors.volumeDown,
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
          })) as any
      );
      const movingWindow: number[] = [];
      const volumeAverageData = bars.flatMap((bar) => {
        if (bar.volume === null) return [];
        movingWindow.push(bar.volume);
        if (movingWindow.length > 20) movingWindow.shift();
        if (movingWindow.length < 20) return [];
        return [{ time: bar.date, value: movingWindow.reduce((sum, value) => sum + value, 0) / 20 }];
      });
      const volumeAverage = chart.addSeries(
        LineSeries,
        { color: colors.volumeAverage, lineWidth: 2, priceLineVisible: false, title: "VOL SMA 20" },
        volumePaneIndex,
      );
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      volumeAverage.setData(volumeAverageData as any);
      chart.priceScale("right", volumePaneIndex).applyOptions({ scaleMargins: { top: 0.14, bottom: 0.02 } });
      volumeRef.current = volumeSeries;
    }

    if (showRsi) {
      const rsiSeries = chart.addSeries(
        LineSeries,
        { color: colors.rsi, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, title: "RSI 14" },
        paneLayout.rsi!,
      );
      rsiSeries.setData(
        bars
          .filter((b) => b.rsi !== null)
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          .map((b) => ({ time: b.date, value: b.rsi as number })) as any
      );
      rsiSeries.createPriceLine({ price: 60, color: colors.rsiBand, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "RSI UPPER 60" });
      rsiSeries.createPriceLine({ price: 40, color: colors.rsiBand, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "RSI LOWER 40" });
      chart.priceScale("right", paneLayout.rsi!).applyOptions({ scaleMargins: { top: 0.06, bottom: 0.06 } });
      rsiRef.current = rsiSeries;
    } else {
      rsiRef.current = null;
    }

    if (relativeLine?.length && paneLayout.relativeStrength !== null) {
      const relativeSeries = chart.addSeries(
        LineSeries,
        {
          color: colors.relativeStrength,
          lineWidth: 2,
          priceLineVisible: false,
          title: `RS vs ${benchmarkLabel}`,
          priceFormat: { type: "price", precision: 2, minMove: 0.01 },
        },
        paneLayout.relativeStrength,
      );
      relativeSeries.setData(relativeLine.map(({ date, value }) => ({ time: date, value: Number(value) })));
      relativeSeries.createPriceLine({ price: 100, color: colors.rsiBand, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false });
    }

    const panes = chart.panes();
    panes[0]?.setStretchFactor(paneLayout.priceWeight);
    if (paneLayout.volume !== null) panes[paneLayout.volume]?.setStretchFactor(paneLayout.volumeWeight);
    if (paneLayout.rsi !== null) panes[paneLayout.rsi]?.setStretchFactor(paneLayout.rsiWeight);

    if (paneLayout.relativeStrength !== null) panes[paneLayout.relativeStrength]?.setStretchFactor(paneLayout.relativeStrengthWeight);

    chart.timeScale().fitContent();

    const handleCrosshairMove = (param: MouseEventParams) => {
      setHoverLogical(typeof param.logical === "number" ? param.logical : null);
    };
    chart.subscribeCrosshairMove(handleCrosshairMove);

    return () => {
      chart.unsubscribeCrosshairMove(handleCrosshairMove);
      chart.remove();
      chartRef.current = null;
      candlesRef.current = null;
      rsiRef.current = null;
      volumeRef.current = null;
      overlayRefs.current = {};
      setChartApi(null);
      setSeriesApi(null);
      setDrawingContainer(null);
    };
  }, [bars, showRsi, relativeLine, benchmarkLabel]);

  // Overlay toggles (EMA/VWAP/Bollinger): add/remove individual lines on
  // the existing chart instance, without recreating candles/RSI/volume.
  // Safe to do incrementally — every overlay targets pane 0,
  // which always exists, so there's no pane-clamping risk here (see the
  // effect above for why RSI can't be managed this same lightweight way).
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !bars || bars.length === 0) return;
    const colors = readThemeColors();

    const lineOverlay = (key: OverlayKey, field: keyof ChartBar, color: string, lineWidth: 1 | 2 = 1) => {
      const active = overlays[key];
      const existing = overlayRefs.current[key];
      if (active && !existing) {
        const series = chart.addSeries(LineSeries, { color, lineWidth, priceLineVisible: false }, 0);
        series.setData(
          bars
            .filter((b) => b[field] !== null)
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            .map((b) => ({ time: b.date, value: b[field] as number })) as any
        );
        overlayRefs.current[key] = series;
      } else if (!active && existing) {
        chart.removeSeries(existing);
        delete overlayRefs.current[key];
      }
    };

    lineOverlay("ema_9", "ema_9", colors.ema9, 1);
    lineOverlay("ema_20", "ema_20", colors.accent, 1);
    lineOverlay("ema_50", "ema_50", colors.up, 1);
    lineOverlay("ema_200", "ema_200", colors.down, 1);
    lineOverlay("vwap", "vwap", colors.accentPeak, 2);

    const bbActive = overlays.bb;
    const bbExisting = overlayRefs.current["bb_upper"];
    if (bbActive && !bbExisting) {
      (["bb_upper", "bb_mid", "bb_lower"] as const).forEach((field) => {
        const series = chart.addSeries(
          LineSeries,
          { color: colors.text, lineWidth: 1, priceLineVisible: false },
          0
        );
        series.setData(
          bars
            .filter((b) => b[field] !== null)
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            .map((b) => ({ time: b.date, value: b[field] as number })) as any
        );
        overlayRefs.current[field] = series;
      });
    } else if (!bbActive && bbExisting) {
      (["bb_upper", "bb_mid", "bb_lower"] as const).forEach((field) => {
        const series = overlayRefs.current[field];
        if (series) {
          chart.removeSeries(series);
          delete overlayRefs.current[field];
        }
      });
    }
  }, [bars, chartApi, overlays]);

  // Re-theme the chart in place when the user toggles light/dark — the
  // series were created with a snapshot of the colors, so this only needs
  // to touch layout/grid; candle/RSI/delivery colors stay set at creation
  // (re-toggling timeframe recreates them with the new theme anyway).
  useEffect(() => {
    const observer = new MutationObserver(() => {
      if (!chartRef.current) return;
      const colors = readThemeColors();
      chartRef.current.applyOptions({
        layout: { textColor: colors.text },
        grid: { vertLines: { color: colors.border }, horzLines: { color: colors.border } },
        rightPriceScale: { borderColor: colors.border },
        timeScale: { borderColor: colors.border },
      });
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  function handleScreenshot() {
    const chart = chartRef.current;
    if (!chart) return;
    const canvas = chart.takeScreenshot();
    const link = document.createElement("a");
    link.download = `${symbol}_${timeframe}.png`;
    link.href = canvas.toDataURL("image/png");
    link.click();
  }

  useEffect(() => {
    const onChange = () => {
      if (!fallbackFullscreen.current) setExpanded(document.fullscreenElement === wrapperRef.current);
    };
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  useEffect(() => {
    if (!expanded) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const keydown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && fallbackFullscreen.current) {
        fallbackFullscreen.current = false;
        setExpanded(false);
      }
      if (event.key !== "Tab") return;
      const controls = wrapperRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), [tabindex="0"]');
      if (!controls?.length) return;
      const first = controls[0], last = controls[controls.length-1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", keydown);
    const fullscreenButton = fullscreenButtonRef.current;
    fullscreenButton?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", keydown);
      fullscreenButton?.focus();
    };
  }, [expanded]);

  async function handleFullscreen() {
    const el = wrapperRef.current;
    if (!el) return;
    if (expanded) {
      if (document.fullscreenElement === el) await document.exitFullscreen();
      fallbackFullscreen.current = false;
      setExpanded(false);
      return;
    }
    try {
      if (!document.fullscreenEnabled || !el.requestFullscreen) throw new Error("native_fullscreen_unavailable");
      await el.requestFullscreen();
      setExpanded(true);
    } catch {
      // iPhone/embedded browsers may reject native fullscreen. Keep the
      // same chart instance and viewport in an accessible expanded view.
      fallbackFullscreen.current = true;
      setExpanded(true);
    }
  }

  function handleZoom(factor: number) {
    const chart = chartRef.current;
    if (!chart) return;
    const range = chart.timeScale().getVisibleLogicalRange();
    if (!range) return;
    const center = (range.from + range.to) / 2;
    const halfWidth = ((range.to - range.from) / 2) * factor;
    chart.timeScale().setVisibleLogicalRange({ from: center - halfWidth, to: center + halfWidth });
  }

  function handleAutoFit() {
    chartRef.current?.timeScale().fitContent();
  }

  // The bar the OHLC corner overlay shows: the crosshair-hovered one, or
  // the latest bar when not hovering. hoverLogical can be stale/out of
  // range right after a symbol/timeframe switch (it's an index into the
  // previous bars array), so it's clamped here rather than reset via a
  // synchronous setState-in-effect.
  const displayBar =
    bars && bars.length > 0
      ? hoverLogical !== null && hoverLogical >= 0 && hoverLogical < bars.length
        ? bars[hoverLogical]
        : bars[bars.length - 1]
      : null;
  const displayBarIndex =
    bars && displayBar ? (hoverLogical !== null && hoverLogical >= 0 && hoverLogical < bars.length ? hoverLogical : bars.length - 1) : null;
  const prevBar = bars && displayBarIndex !== null && displayBarIndex > 0 ? bars[displayBarIndex - 1] : null;
  const displayChangePct = displayBar && prevBar ? ((displayBar.close - prevBar.close) / prevBar.close) * 100 : null;

  const activeIndicatorCount = Number(showRsi) + Number(showRelativeStrength) + Object.values(overlays).filter(Boolean).length;

  const isComparing = Boolean(jumpTarget) && Boolean(bars);

  return (
    <div
      ref={wrapperRef}
      className={`flex flex-col rounded-2xl border p-4 backdrop-blur-xl backdrop-saturate-150 ${stretch ? "h-[650px] lg:h-[700px] xl:h-auto xl:min-h-[700px] xl:flex-1" : "h-[650px] lg:h-[700px]"}`}
      role={expanded ? "dialog" : undefined}
      aria-modal={expanded ? true : undefined}
      aria-label={expanded ? `${symbol} expanded chart` : undefined}
      style={{
        borderColor: "color-mix(in srgb, var(--accent-up) 22%, var(--border))",
        backgroundColor: expanded ? "var(--bg)" : "color-mix(in srgb, var(--surface) 55%, transparent)",
        ...(expanded ? { position: "fixed", inset: 0, zIndex: 1000, width: "100%", height: "100dvh", borderRadius: 0 } as const : {}),
      }}
    >
      <div className="mb-2 flex shrink-0 flex-wrap items-center justify-between gap-2">
        <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>{isComparing ? "Historical comparison" : "Price chart"}</h3>
        <button ref={fullscreenButtonRef} type="button" aria-pressed={expanded} onClick={handleFullscreen} className="min-h-11 rounded-lg border px-3 text-sm font-semibold" style={{borderColor:"var(--accent-up)",color:"var(--accent-up-text)"}}>{expanded ? "Exit full screen" : "Full screen"}</button>
      </div>
      {isComparing && jumpTarget && bars ? (
        <>
          <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3">
            <button onClick={onExitComparison} className="rounded-full px-3 py-1 text-xs" style={toggleButtonStyle(false)}>
              Exit comparison
            </button>
          </div>
          <div className="flex min-h-0 flex-1 flex-col gap-3 sm:flex-row">
            <ComparisonPane label={`Recent — ${symbol}`} bars={bars} range={jumpTarget.target} markerLabel="Target" />
            <ComparisonPane label={`Historical match — ${symbol}`} bars={bars} range={jumpTarget.match} markerLabel="Match" />
          </div>
        </>
      ) : (
        <>
          <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex gap-1 text-xs">
                {TIMEFRAMES.map((tf) => {
                  const isIntraday = tf.value === "15m" || tf.value === "1h";
                  const disabled = isIntraday && !hasIntraday;
                  return (
                    <button
                      key={tf.value}
                      onClick={() => !disabled && setTimeframe(tf.value)}
                      disabled={disabled}
                      title={disabled ? "No intraday data for this symbol" : undefined}
                      className="rounded-full px-3 py-1 uppercase"
                      style={toggleButtonStyle(timeframe === tf.value, disabled)}
                    >
                      {tf.label}
                    </button>
                  );
                })}
              </div>

              <div className="relative" ref={indicatorsRef}>
                <button
                  onClick={() => setIndicatorsOpen((v) => !v)}
                  className="rounded-full px-3 py-1 text-xs"
                  style={toggleButtonStyle(indicatorsOpen || activeIndicatorCount > 0)}
                >
                  Indicators ({activeIndicatorCount} active) ▾
                </button>
                {indicatorsOpen && (
                  <div
                    className="absolute right-0 top-full z-20 mt-1 w-48 rounded-xl border p-2"
                    style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
                  >
                    <IndicatorCheckbox label="RSI" checked={showRsi} onChange={() => setShowRsi((v) => !v)} />
                    {relativeStrength !== undefined && (
                      <IndicatorCheckbox
                        label="Relative Strength"
                        checked={showRelativeStrength}
                        onChange={() => {
                          setShowRelativeStrength((active) => !active);
                          if (!showRelativeStrength) setTimeframe("1d");
                          setIndicatorsOpen(false);
                        }}
                      />
                    )}
                    <div className="my-1 border-t" style={{ borderColor: "var(--border)" }} />
                    {OVERLAY_TOGGLES.map((o) => (
                      <IndicatorCheckbox
                        key={o.key}
                        label={o.label}
                        checked={overlays[o.key]}
                        onChange={() => setOverlays((prev) => ({ ...prev, [o.key]: !prev[o.key] }))}
                      />
                    ))}
                  </div>
                )}
              </div>

              <DrawingToolbar activeTool={activeTool} onSetActiveTool={setActiveTool} selectedId={selectedId} onDeleteSelected={deleteSelected} />
              <DrawingPersistenceStatus persistence={persistence} />
              {preferencesReady && (
                <span className="text-[11px]" style={{ color: "var(--text-secondary)" }} role="status">
                  Chart view saved on this browser
                </span>
              )}

              <div className="flex gap-1 text-xs">
                <button onClick={handleScreenshot} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)}>
                  Screenshot
                </button>
              </div>
            </div>
          </div>

          {showRelativeStrength && (
            <div className="mb-2 flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs" style={{ color: "var(--text-secondary)" }}>
              <label className="flex items-center gap-2">
                RS benchmark
                <select
                  value={benchmarkKey}
                  onChange={(event) => setBenchmarkKey(event.target.value === "sector" ? "sector" : "market")}
                  className="rounded-md border px-2 py-1"
                  style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text-primary)" }}
                >
                  <option value="market">Nifty 50</option>
                  <option value="sector">Sector Index</option>
                </select>
              </label>
              <span role="status">
                {latestRelativePoint
                  ? `${benchmarkLabel} · ${Number(latestRelativePoint.value).toFixed(2)} · Base 100 · Confirmed ${formatDisplayDate(latestRelativePoint.date)}${relativeIsStale ? " · Latest session pending" : ""}`
                  : relativeStatus}
              </span>
            </div>
          )}

          {error && (
            <p className="text-sm" style={{ color: "var(--down-text)" }}>
              {error}
            </p>
          )}
          {!error && !bars && <div className="flex-1 animate-pulse rounded-xl" style={{ backgroundColor: "var(--surface)" }} />}

          <div className="relative min-h-0 flex-1">
            {displayBar && (
              <div
                className="pointer-events-none absolute left-2 top-2 z-10 rounded-lg px-3 py-2 text-xs"
                style={{
                  backgroundColor: "color-mix(in srgb, var(--surface) 85%, transparent)",
                  border: "1px solid var(--border)",
                  color: "var(--text-primary)",
                }}
              >
                <div className="font-medium">
                  {symbol} · {TIMEFRAMES.find((t) => t.value === timeframe)?.label ?? timeframe}
                </div>
                <div className="mt-0.5 flex flex-wrap gap-2" style={{ color: "var(--text-secondary)" }}>
                  <span>
                    O <span style={{ color: "var(--text-primary)" }}>{displayBar.open.toFixed(2)}</span>
                  </span>
                  <span>
                    H <span style={{ color: "var(--text-primary)" }}>{displayBar.high.toFixed(2)}</span>
                  </span>
                  <span>
                    L <span style={{ color: "var(--text-primary)" }}>{displayBar.low.toFixed(2)}</span>
                  </span>
                  <span>
                    C <span style={{ color: "var(--text-primary)" }}>{displayBar.close.toFixed(2)}</span>
                  </span>
                  {displayChangePct !== null && (
                    <span style={{ color: displayChangePct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
                      {displayChangePct >= 0 ? "+" : ""}
                      {displayChangePct.toFixed(2)}%
                    </span>
                  )}
                </div>
              </div>
            )}
            <div ref={containerRef} className={stretch ? "h-full xl:absolute xl:inset-0" : "h-full"} />
          </div>

          {bars && (
            <div className="mt-1 flex shrink-0 flex-wrap items-center justify-center gap-2 text-xs">
              <span className="mr-auto text-xs" style={{color:"var(--text-secondary)"}}>Price → Volume{showRsi ? " → RSI" : ""}{latestRelativePoint ? " → RS" : ""}{expanded ? " · Esc to return" : ""}</span>
              <button onClick={() => handleZoom(1.25)} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)} title="Zoom out">
                −
              </button>
              <button onClick={handleAutoFit} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)}>
                Auto-fit
              </button>
              <button onClick={() => handleZoom(0.8)} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)} title="Zoom in">
                +
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
