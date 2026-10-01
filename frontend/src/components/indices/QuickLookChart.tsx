"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type MouseEventParams,
  type UTCTimestamp,
} from "lightweight-charts";
import { getIndexQuicklookChart, getStockQuicklookChart } from "@/lib/api";
import { IndicatorCheckbox } from "@/components/ui/IndicatorCheckbox";
import { DrawingToolbar } from "@/components/charts/DrawingToolbar";
import { DrawingPersistenceStatus } from "@/components/charts/DrawingPersistenceStatus";
import { useDrawingTools } from "@/components/charts/useDrawingTools";
import type { QuicklookBar, QuicklookChartResponse, QuicklookTimeframe } from "@/types/all-index";
import type { CanonicalChartOverlays } from "@/types/research-v2";
import type { QuickLookKind } from "./useQuickLookHover";

const REFRESH_INTERVAL_MS = 60_000;

// Candle SIZE, not a date window (redesigned 2026-08-21 -- see the build
// brief in the plan history for the live-tested depth-per-size evidence
// this maps to). 15m/1h are genuinely intraday ("5m" replaced by "15m"
// 2026-08-22, matching trend_analyzer.py's own timeframes 1:1); 1d/1w/1m
// are daily-granularity, continuous, full available depth -- matching
// PriceChart's own 1d/1w/1m convention rather than the old
// "1D=today,1W=7-day-window" model.
const TIMEFRAMES: { value: QuicklookTimeframe; label: string }[] = [
  { value: "15m", label: "15m" },
  { value: "1h", label: "1H" },
  { value: "1d", label: "1D" },
  { value: "1w", label: "1W" },
  { value: "1m", label: "1M" },
];

function isIntraday(timeframe: QuicklookTimeframe): boolean {
  return timeframe === "15m" || timeframe === "1h";
}

type OverlayKey = "ema_9" | "ema_20" | "ema_50" | "ema_200" | "vwap" | "bb" | "volume";
type LayerKey = "order_blocks" | "fair_value_gaps" | "liquidity";

const OVERLAY_TOGGLES: { key: OverlayKey; label: string }[] = [
  { key: "ema_9", label: "EMA 9" },
  { key: "ema_20", label: "EMA 20" },
  { key: "ema_50", label: "EMA 50" },
  { key: "ema_200", label: "EMA 200" },
  { key: "vwap", label: "VWAP" },
  { key: "bb", label: "Bollinger" },
  { key: "volume", label: "Volume" },
];

const LAYER_TOGGLES: { key: LayerKey; label: string }[] = [
  { key: "order_blocks", label: "Order Blocks" },
  { key: "fair_value_gaps", label: "FVGs" },
  { key: "liquidity", label: "Liquidity sweeps" },
];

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
    warning: v("--warning-text", "#F7C948"),
    ema9: "color-mix(in srgb, var(--accent-peak) 50%, var(--text-secondary))",
    // Distinct from both support (up/green) and resistance (down/red) --
    // theme-aware near-white/near-black text-primary rather than a
    // hardcoded literal, same token every other foreground element uses.
    cmp: v("--text-primary", "#E8F5F2"),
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

function barTime(b: QuicklookBar, timeframe: QuicklookTimeframe) {
  return isIntraday(timeframe) ? ((Math.floor(new Date(b.date).getTime() / 1000)) as UTCTimestamp) : b.date;
}

// Click-state chart for the Indices tile grid / constituent table quick
// look -- continuous, pannable/zoomable, candle-size toggle (not a fixed
// date window, see TIMEFRAMES above). Shared across index<->stock swaps
// within one open IndexDrilldownPanel (kind/name change as props, no
// remount) -- the chart/candle series is created exactly once and every
// subsequent change (timeframe swap, target swap, live refresh) only
// calls setData()/update() on it, never recreates it.
export function QuickLookChart({
  kind,
  name,
  statLabel,
  statValue,
  srLevels,
  contextOverlays,
  initialData,
}: {
  kind: QuickLookKind;
  name: string;
  statLabel: string;
  statValue: string;
  // Support/resistance zones to draw as dashed reference lines, keyed by
  // the SAME candle-size values as this chart's own TIMEFRAMES (approved
  // mockup, 2026-08-22) -- looked up against whichever size is currently
  // active internally, so the caller hands over the whole map once rather
  // than needing to track this chart's own timeframe state itself. Optional
  // and additive: Indices' IndexDrilldownPanel usage omits it entirely and
  // just doesn't draw any lines, unaffected. Arrays (not single price),
  // one dashed line per zone -- caller is responsible for capping to a
  // sane count (approved fix, 2026-08-22: top 3 strongest per side).
  // `confluent` (cross-timeframe S/R confluence, 2026-08-22) renders that
  // one zone's line thicker -- thickness only, no separate badge/label.
  srLevels?: Partial<Record<QuicklookTimeframe, { support: { price: number; confluent: boolean }[]; resistance: { price: number; confluent: boolean }[] }>>;
  // Optional canonical structural context. Only one latest zone/event per
  // layer is projected by the caller; all layers remain off until enabled.
  contextOverlays?: Partial<Record<QuicklookTimeframe, CanonicalChartOverlays>>;
  // Research v2 can seed the chart from the exact canonical OHLCV
  // snapshot used by its engines. Other callers omit this and retain the
  // existing endpoint-driven behavior.
  initialData?: Partial<Record<QuicklookTimeframe, QuicklookChartResponse>>;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candlesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const overlayRefs = useRef<Partial<Record<string, ISeriesApi<"Line">>>>({});
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const srLineRefs = useRef<{ support: IPriceLine[]; resistance: IPriceLine[] }>({ support: [], resistance: [] });
  const contextLineRefs = useRef<IPriceLine[]>([]);
  const requestKeyRef = useRef("");

  const [timeframe, setTimeframe] = useState<QuicklookTimeframe>("1d");
  const [results, setResults] = useState<Partial<Record<QuicklookTimeframe, QuicklookChartResponse>>>(initialData ?? {});
  const [latestBar, setLatestBar] = useState<QuicklookBar | null>(null);
  const [hoverLogical, setHoverLogical] = useState<number | null>(null);
  const [atLeftEdge, setAtLeftEdge] = useState(false);
  const [overlays, setOverlays] = useState<Record<OverlayKey | LayerKey, boolean>>({
    ema_9: false,
    ema_20: false,
    ema_50: false,
    ema_200: false,
    vwap: false,
    bb: false,
    volume: false,
    order_blocks: false,
    fair_value_gaps: false,
    liquidity: false,
  });
  const [indicatorsOpen, setIndicatorsOpen] = useState(false);
  const indicatorsRef = useRef<HTMLDivElement>(null);
  const [layersOpen, setLayersOpen] = useState(false);
  const layersRef = useRef<HTMLDivElement>(null);

  // Mirrors of chartRef/candlesRef as state (not just refs) purely so
  // useDrawingTools' effect re-runs once they're actually created --
  // refs alone don't trigger a re-render when set inside the chart-init
  // effect below.
  const [chartApi, setChartApi] = useState<IChartApi | null>(null);
  const [seriesApi, setSeriesApi] = useState<ISeriesApi<"Candlestick"> | null>(null);
  const [drawingContainer, setDrawingContainer] = useState<HTMLDivElement | null>(null);
  const { activeTool, setActiveTool, selectedId, deleteSelected, persistence } = useDrawingTools({
    chart: chartApi,
    series: seriesApi,
    container: drawingContainer,
    symbol: name,
    timeframe,
    chartContext: "quicklook",
    timeEncoding: timeframe === "15m" || timeframe === "1h" ? "timestamp" : "business-day",
  });

  useEffect(() => {
    if (!indicatorsOpen && !layersOpen) return;
    function handleClickOutside(e: MouseEvent) {
      if (indicatorsRef.current && !indicatorsRef.current.contains(e.target as Node)) setIndicatorsOpen(false);
      if (layersRef.current && !layersRef.current.contains(e.target as Node)) setLayersOpen(false);
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [indicatorsOpen, layersOpen]);

  // Reset per-target state the instant kind/name changes, adjusted during
  // render rather than in a useEffect -- avoids a race where the fetch
  // effect below could run against not-yet-reset state. Same pattern
  // PriceChart.tsx uses for its own jumpTarget prop. Overlay selection is
  // deliberately NOT reset here -- an indicator choice is a viewing
  // preference independent of which symbol is being looked at, same as
  // PriceChart itself never clears overlays on a symbol change.
  const targetKey = `${kind}:${name}`;
  const [prevTargetKey, setPrevTargetKey] = useState(targetKey);
  const [prevInitialData, setPrevInitialData] = useState(initialData);
  if (targetKey !== prevTargetKey) {
    setPrevTargetKey(targetKey);
    setPrevInitialData(initialData);
    setResults(initialData ?? {});
    setTimeframe("1d");
  } else if (initialData !== prevInitialData) {
    setPrevInitialData(initialData);
    setResults(initialData ?? {});
  }

  const fetchCurrent = useCallback(
    (isBackgroundRefresh: boolean) => {
      const key = `${kind}:${name}:${timeframe}`;
      requestKeyRef.current = key;
      const fetcher = kind === "index" ? getIndexQuicklookChart(name, timeframe) : getStockQuicklookChart(name, timeframe);
      fetcher
        .then((res) => {
          if (requestKeyRef.current !== key) return;
          setResults((prev) => ({ ...prev, [timeframe]: res }));
        })
        .catch(() => {
          if (isBackgroundRefresh) return;
          if (requestKeyRef.current !== key) return;
          setResults((prev) => ({ ...prev, [timeframe]: { available: false, reason: "not_available" } }));
        });
    },
    [kind, name, timeframe]
  );

  useEffect(() => {
    if (results[timeframe]) return;
    fetchCurrent(false);
  }, [timeframe, results, fetchCurrent]);

  const current = results[timeframe];

  const bars = useMemo(() => {
    if (!current?.available) return [];
    const raw = current.bars ?? [];
    // Backend now returns ascending order for every source -- sorted
    // defensively anyway, cheap insurance against a future source
    // inconsistency rather than trusting every path to stay correct.
    return [...raw].sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
  }, [current]);

  // Reset during render when `bars` changes reference (a fresh
  // fetch/target/timeframe swap), same pattern as the targetKey reset
  // above -- not an effect, since this is a plain "state derived from a
  // changed value" case, not a sync-with-external-system one. latestBar
  // has a SECOND updater too (refreshTick's imperative setLatestBar on
  // each live-refresh tick), which this render-time reset doesn't
  // interfere with -- it only fires when `bars` itself actually changes.
  const [prevBars, setPrevBars] = useState(bars);
  if (prevBars !== bars) {
    setPrevBars(bars);
    setLatestBar(bars.length > 0 ? bars[bars.length - 1] : null);
  }

  // Chart + candlestick series created exactly once per mount, and every
  // subsequent update goes through setData()/update() -- never recreated
  // on a timeframe/target swap or a live refresh tick. Crosshair
  // subscription lives in this same effect since it also only needs to
  // attach once.
  useEffect(() => {
    if (chartRef.current || !containerRef.current) return;
    const colors = readThemeColors();
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "transparent" }, textColor: colors.text },
      grid: { vertLines: { color: colors.border }, horzLines: { color: colors.border } },
      rightPriceScale: { borderColor: colors.border, scaleMargins: { top: 0.1, bottom: 0.1 } },
      timeScale: { borderColor: colors.border },
      autoSize: true,
    });
    chartRef.current = chart;
    candlesRef.current = chart.addSeries(CandlestickSeries, {
      upColor: colors.up,
      downColor: colors.down,
      borderVisible: false,
      wickUpColor: colors.up,
      wickDownColor: colors.down,
      // Explicit, not left to default -- the default CMP/last-value price
      // line otherwise inherits the last candle's up/down color, which is
      // visually identical to a same-colored S/R line drawn at a nearby
      // price (reported bug, 2026-08-22).
      priceLineColor: colors.cmp,
    });
    setChartApi(chart);
    setSeriesApi(candlesRef.current);
    setDrawingContainer(containerRef.current);

    const handleCrosshairMove = (param: MouseEventParams) => {
      setHoverLogical(typeof param.logical === "number" ? param.logical : null);
    };
    chart.subscribeCrosshairMove(handleCrosshairMove);

    const handleRangeChange = () => {
      const range = chart.timeScale().getVisibleLogicalRange();
      setAtLeftEdge(Boolean(range && range.from <= 0));
    };
    chart.timeScale().subscribeVisibleLogicalRangeChange(handleRangeChange);

    return () => {
      chart.unsubscribeCrosshairMove(handleCrosshairMove);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(handleRangeChange);
      chart.remove();
      chartRef.current = null;
      candlesRef.current = null;
      overlayRefs.current = {};
      setChartApi(null);
      setSeriesApi(null);
      setDrawingContainer(null);
    };
  }, []);

  useEffect(() => {
    if (!candlesRef.current) return;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    candlesRef.current.setData(bars.map((b) => ({ time: barTime(b, timeframe), open: b.open, high: b.high, low: b.low, close: b.close })) as any);
    chartRef.current?.timeScale().fitContent();
    setHoverLogical(null);
  }, [bars, timeframe]);

  // S/R reference lines -- dashed, support green / resistance red, per
  // Trend Analyzer's approved mockup. One line per zone (approved fix,
  // 2026-08-22: caller sends the top-3-strongest-per-side zones, not just
  // the single nearest) so real confluence at multiple price levels is
  // visible, not collapsed to one line each side. Re-synced (not recreated
  // from scratch) whenever the active timeframe or the caller's srLevels
  // map changes -- there's no "update a price line's price" API, so this
  // removes and recreates the full set every time, not the whole chart.
  useEffect(() => {
    const series = candlesRef.current;
    if (!series) return;
    const colors = readThemeColors();
    const levels = srLevels?.[timeframe];

    srLineRefs.current.support.forEach((line) => series.removePriceLine(line));
    srLineRefs.current.resistance.forEach((line) => series.removePriceLine(line));

    srLineRefs.current.support = (levels?.support ?? []).map((level) =>
      series.createPriceLine({
        price: level.price,
        color: colors.up,
        // Cross-timeframe S/R confluence (approved fix, 2026-08-22):
        // confirmed by a higher timeframe's own strongest zone -> drawn
        // noticeably thicker (1 -> 3, lightweight-charts' own width
        // ceiling), thickness alone signaling it per spec -- no separate
        // badge/label.
        lineWidth: level.confluent ? 3 : 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "Support",
      })
    );
    srLineRefs.current.resistance = (levels?.resistance ?? []).map((level) =>
      series.createPriceLine({
        price: level.price,
        color: colors.down,
        lineWidth: level.confluent ? 3 : 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "Resistance",
      })
    );
  }, [srLevels, timeframe, bars]);

  // Structural context layers stay separate from S/R so the default chart is
  // clean. Each zone uses two quiet boundaries plus one labelled midpoint;
  // this preserves the range without flooding the price axis with labels.
  useEffect(() => {
    const series = candlesRef.current;
    if (!series) return;
    const colors = readThemeColors();
    contextLineRefs.current.forEach((line) => series.removePriceLine(line));
    contextLineRefs.current = [];
    const active = contextOverlays?.[timeframe];
    if (!active) return;

    const drawZones = (zones: CanonicalChartOverlays[LayerKey], color: string) => {
      zones.forEach((zone) => {
        const lower = Number(zone.lower);
        const upper = Number(zone.upper);
        const center = Number(zone.center);
        if (![lower, upper, center].every(Number.isFinite) || upper <= lower) return;
        contextLineRefs.current.push(
          series.createPriceLine({
            price: lower,
            color,
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: false,
            title: "",
          }),
          series.createPriceLine({
            price: upper,
            color,
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: false,
            title: "",
          }),
          series.createPriceLine({
            price: center,
            color,
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: zone.label,
          }),
        );
      });
    };

    if (overlays.order_blocks) drawZones(active.order_blocks, colors.accentPeak);
    if (overlays.fair_value_gaps) drawZones(active.fair_value_gaps, colors.accent);
    if (overlays.liquidity) drawZones(active.liquidity, colors.warning);

    return () => {
      contextLineRefs.current.forEach((line) => series.removePriceLine(line));
      contextLineRefs.current = [];
    };
  }, [contextOverlays, timeframe, overlays.order_blocks, overlays.fair_value_gaps, overlays.liquidity]);

  // EMA/VWAP/Bollinger overlays -- stock-only (bars simply won't carry
  // these fields for an index response, so a toggled-on overlay with no
  // data just renders nothing rather than needing a separate guard).
  // Added/removed incrementally rather than recreating the whole chart,
  // same pattern PriceChart.tsx uses for its own overlay toggles.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || bars.length === 0) return;
    const colors = readThemeColors();

    const lineOverlay = (key: OverlayKey, field: keyof QuicklookBar, color: string, lineWidth: 1 | 2 = 1) => {
      const active = overlays[key];
      const existing = overlayRefs.current[key];
      if (active && !existing) {
        const series = chart.addSeries(LineSeries, { color, lineWidth, priceLineVisible: false }, 0);
        series.setData(
          bars
            .filter((b) => b[field] !== null && b[field] !== undefined)
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            .map((b) => ({ time: barTime(b, timeframe), value: b[field] as number })) as any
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
        const series = chart.addSeries(LineSeries, { color: colors.text, lineWidth: 1, priceLineVisible: false }, 0);
        series.setData(
          bars
            .filter((b) => b[field] !== null && b[field] !== undefined)
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            .map((b) => ({ time: barTime(b, timeframe), value: b[field] as number })) as any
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
  }, [bars, overlays, timeframe]);

  // Volume -- standard histogram pane below the price chart (own pane,
  // not overlaid on the price scale), stock-only same as the other
  // indicator toggles (bars simply carry no `volume` for an index).
  // Added/removed as a dedicated pane (lightweight-charts v5 native
  // multi-pane support) rather than squeezed onto the price series'
  // own scale, matching "standard volume-bar convention" below the chart.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || bars.length === 0) return;
    const colors = readThemeColors();
    const active = overlays.volume;
    const existing = volumeSeriesRef.current;

    if (active) {
      const series =
        existing ?? chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "volume", color: colors.up }, 1);
      if (!existing) {
        series.priceScale().applyOptions({ scaleMargins: { top: 0.1, bottom: 0 } });
        volumeSeriesRef.current = series;
        chart.panes()[0]?.setStretchFactor(3);
        chart.panes()[1]?.setStretchFactor(1);
      }
      // Re-set on every bars change too (target/timeframe swap while
      // Volume is already on) -- not just at creation.
      series.setData(
        bars
          .filter((b) => b.volume !== null && b.volume !== undefined)
          .map((b) => ({
            time: barTime(b, timeframe),
            value: b.volume as number,
            color: b.close >= b.open ? colors.up : colors.down,
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
          })) as any
      );
    } else if (!active && existing) {
      chart.removeSeries(existing);
      volumeSeriesRef.current = null;
      chart.removePane(1);
    }
  }, [bars, overlays.volume, timeframe]);

  // 60s auto-refresh, visibility-gated (pauses on tab-hidden, resumes on
  // visible), re-anchored on every target/timeframe swap. Deliberately
  // does NOT go through fetchCurrent/setResults -- that would recompute
  // `bars` and re-run the full setData() effect above, redrawing
  // potentially thousands of candles every tick. Instead this patches
  // just the newest candle via series.update() (lightweight-charts' own
  // built-in "replace/append the last point" mechanism) and updates
  // `latestBar` (a small separate state) for the corner overlay. Note:
  // the underlying fetch still re-requests the full candle-size response
  // (no lightweight "just the latest bar" endpoint exists yet) -- this
  // saves the expensive chart re-render, not the network call; a
  // dedicated lightweight endpoint would be the natural next step if
  // that turns out to matter in practice.
  const refreshTick = useCallback(() => {
    const fetcher = kind === "index" ? getIndexQuicklookChart(name, timeframe) : getStockQuicklookChart(name, timeframe);
    fetcher
      .then((res) => {
        if (!res.available || !res.bars || res.bars.length === 0) return;
        const sorted = [...res.bars].sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
        const newest = sorted[sorted.length - 1];
        setLatestBar(newest);
        candlesRef.current?.update({
          time: barTime(newest, timeframe),
          open: newest.open,
          high: newest.high,
          low: newest.low,
          close: newest.close,
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
        } as any);
        if (volumeSeriesRef.current && newest.volume !== null && newest.volume !== undefined) {
          const colors = readThemeColors();
          volumeSeriesRef.current.update({
            time: barTime(newest, timeframe),
            value: newest.volume,
            color: newest.close >= newest.open ? colors.up : colors.down,
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
          } as any);
        }
      })
      .catch(() => {
        // transient failure mid-refresh -- leave the chart showing its
        // last-known-good tip, try again next tick, no retry storm.
      });
  }, [kind, name, timeframe]);

  useEffect(() => {
    let interval: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (interval) return;
      interval = setInterval(refreshTick, REFRESH_INTERVAL_MS);
    };
    const stop = () => {
      if (interval) {
        clearInterval(interval);
        interval = null;
      }
    };
    const handleVisibility = () => {
      if (document.visibilityState === "visible") start();
      else stop();
    };
    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [refreshTick]);

  function handleZoom(factor: number) {
    const chart = chartRef.current;
    if (!chart) return;
    const range = chart.timeScale().getVisibleLogicalRange();
    if (!range) return;
    const center = (range.from + range.to) / 2;
    const halfWidth = ((range.to - range.from) / 2) * factor;
    chart.timeScale().setVisibleLogicalRange({ from: center - halfWidth, to: center + halfWidth });
  }

  function handlePan(direction: -1 | 1) {
    const chart = chartRef.current;
    if (!chart) return;
    const range = chart.timeScale().getVisibleLogicalRange();
    if (!range) return;
    const shift = (range.to - range.from) * 0.25 * direction;
    chart.timeScale().setVisibleLogicalRange({ from: range.from + shift, to: range.to + shift });
  }

  function handleResetView() {
    const chart = chartRef.current;
    if (!chart || bars.length === 0) return;
    // A focused recent slice, not fitContent() over the whole loaded
    // range -- with up to ~1,600 bars now loaded for 15m, fitting
    // everything at once would render an unreadably dense chart by
    // default. This is what "reset view" restores to, same default the
    // chart opens with.
    const count = bars.length;
    chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, count - 120), to: count });
  }

  // Sets the initial view to a recent slice (not the full loaded range)
  // whenever bars first populate for a target/timeframe -- separate from
  // the setData effect above so a live refresh (which doesn't touch
  // `bars`) never yanks the user's current pan/zoom position.
  useEffect(() => {
    if (bars.length > 0) handleResetView();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bars]);

  const displayBar = hoverLogical !== null && hoverLogical >= 0 && hoverLogical < bars.length ? bars[hoverLogical] : latestBar;
  const displayIndex = hoverLogical !== null && hoverLogical >= 0 && hoverLogical < bars.length ? hoverLogical : bars.length - 1;
  const prevBar = displayIndex > 0 && displayIndex < bars.length ? bars[displayIndex - 1] : null;
  const displayChangePct = displayBar && prevBar && prevBar.close !== 0 ? ((displayBar.close - prevBar.close) / prevBar.close) * 100 : null;
  const displayDateLabel = displayBar
    ? isIntraday(timeframe)
      ? new Date(displayBar.date).toLocaleString("en-IN", {
          day: "2-digit",
          month: "short",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        })
      : new Date(displayBar.date).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })
    : null;

  const activeOverlayCount = OVERLAY_TOGGLES.reduce((count, item) => count + (overlays[item.key] ? 1 : 0), 0);
  const activeLayerCount = LAYER_TOGGLES.reduce((count, item) => count + (overlays[item.key] ? 1 : 0), 0);

  return (
    <div ref={wrapperRef} className="flex w-full flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-[family-name:var(--font-heading)] text-base font-semibold" style={{ color: "var(--text-primary)" }}>
          {name}
        </h3>
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex gap-1 text-xs">
            {TIMEFRAMES.map((tf) => {
              const attempted = results[tf.value];
              const faded = Boolean(attempted && !attempted.available);
              return (
                <button
                  key={tf.value}
                  onClick={() => setTimeframe(tf.value)}
                  className="rounded-full px-3 py-1 uppercase"
                  style={{
                    backgroundColor: timeframe === tf.value ? "var(--accent-dim)" : "transparent",
                    color: timeframe === tf.value ? "var(--accent-up-text)" : "var(--text-secondary)",
                    opacity: faded ? 0.4 : 1,
                  }}
                  title={faded ? (attempted?.reason === "not_connected" ? "Connect Upstox to see this" : "No data available") : undefined}
                >
                  {tf.label}
                </button>
              );
            })}
          </div>

          {kind === "stock" && (
            <div className="relative" ref={indicatorsRef}>
              <button
                onClick={() => setIndicatorsOpen((v) => !v)}
                className="rounded-full px-3 py-1 text-xs"
                style={toggleButtonStyle(indicatorsOpen || activeOverlayCount > 0)}
              >
                Indicators ({activeOverlayCount}) ▾
              </button>
              {indicatorsOpen && (
                <div
                  className="absolute right-0 top-full z-20 mt-1 w-40 rounded-xl border p-2"
                  style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
                >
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
          )}

          {kind === "stock" && contextOverlays?.[timeframe] && (
            <div className="relative" ref={layersRef}>
              <button
                onClick={() => setLayersOpen((v) => !v)}
                className="rounded-full px-3 py-1 text-xs"
                style={toggleButtonStyle(layersOpen || activeLayerCount > 0)}
              >
                Layers ({activeLayerCount}) ▾
              </button>
              {layersOpen && (
                <div
                  className="absolute right-0 top-full z-20 mt-1 w-44 rounded-xl border p-2"
                  style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
                >
                  <p className="px-2 pb-1 text-[10px] uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>
                    Optional context
                  </p>
                  {LAYER_TOGGLES.map((layer) => (
                    <IndicatorCheckbox
                      key={layer.key}
                      label={layer.label}
                      checked={overlays[layer.key]}
                      onChange={() => setOverlays((prev) => ({ ...prev, [layer.key]: !prev[layer.key] }))}
                    />
                  ))}
                </div>
              )}
            </div>
          )}

          <DrawingToolbar activeTool={activeTool} onSetActiveTool={setActiveTool} selectedId={selectedId} onDeleteSelected={deleteSelected} />
          <DrawingPersistenceStatus persistence={persistence} />
        </div>
      </div>

      <div className="relative h-[320px] w-full">
        {/* Chart container stays unconditionally mounted so containerRef
            never detaches from the DOM -- the persistent chart instance
            would otherwise be silently orphaned the moment bars go
            empty<->available. Loading/unavailable states render as an
            overlay on top instead of replacing the container in the tree. */}
        <div ref={containerRef} className="h-full" />
        {!current && <div className="absolute inset-0 animate-pulse rounded-xl" style={{ backgroundColor: "color-mix(in srgb, var(--surface) 60%, var(--border))" }} />}
        {current && !current.available && (
          <div
            className="absolute inset-0 flex items-center justify-center rounded-xl text-sm"
            style={{ backgroundColor: "color-mix(in srgb, var(--surface) 60%, var(--border))", color: "var(--text-secondary)" }}
          >
            {current.reason === "not_connected" ? "Connect Upstox to see this chart." : "No chart data available."}
          </div>
        )}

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
              {name} · {TIMEFRAMES.find((t) => t.value === timeframe)?.label ?? timeframe}
              {displayDateLabel && <span style={{ color: "var(--text-secondary)" }}> · {displayDateLabel}</span>}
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
              <span className="ml-2">
                {statLabel}: <span style={{ color: "var(--text-primary)" }}>{statValue}</span>
              </span>
            </div>
          </div>
        )}

        {atLeftEdge && bars.length > 0 && (
          <div
            className="pointer-events-none absolute bottom-2 left-2 rounded-full px-2 py-0.5 text-[10px]"
            style={{ backgroundColor: "color-mix(in srgb, var(--surface) 85%, transparent)", color: "var(--text-secondary)" }}
          >
            No earlier data available for {TIMEFRAMES.find((t) => t.value === timeframe)?.label ?? timeframe}
          </div>
        )}
      </div>

      {bars.length > 0 && (
        <div className="flex shrink-0 items-center justify-center gap-2 text-xs">
          <button onClick={() => handlePan(-1)} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)} title="Pan left">
            ◂
          </button>
          <button onClick={() => handleZoom(1.25)} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)} title="Zoom out">
            −
          </button>
          <button onClick={handleResetView} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)}>
            Reset view
          </button>
          <button onClick={() => handleZoom(0.8)} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)} title="Zoom in">
            +
          </button>
          <button onClick={() => handlePan(1)} className="rounded-full px-3 py-1" style={toggleButtonStyle(false)} title="Pan right">
            ▸
          </button>
        </div>
      )}
    </div>
  );
}
