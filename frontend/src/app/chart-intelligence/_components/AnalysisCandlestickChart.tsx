"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type UTCTimestamp,
} from "lightweight-charts";
import { DrawingToolbar } from "@/components/charts/DrawingToolbar";
import { DrawingPersistenceStatus } from "@/components/charts/DrawingPersistenceStatus";
import { useDrawingTools } from "@/components/charts/useDrawingTools";
import type {
  ChartCandle,
  LevelTimeframe,
  LiquiditySweepEvent,
  ProfessionalLevelMap,
  ProfessionalPriceZone,
  TimeframeOrderBlockPlan,
  TimeframePriceLevel,
} from "@/types/chart-intelligence";
import styles from "../chart-intelligence.module.css";

type ChartLayer = "ema20" | "ema50" | "ema200" | "trend" | "rsi" | "volume" | "support" | "resistance" | "orderblocks";
type LevelMode = "focus" | "all" | "off";
type OpenMenu = "indicators" | "levels" | "draw" | null;
export interface CanonicalChartZone {
  id: string;
  label: string;
  lower: number;
  upper: number;
  role: "support" | "resistance" | "orderblock" | "fvg";
  /** The source timeframe determines the chart colour for structural levels. */
  timeframe?: LevelTimeframe;
}
const EMPTY_ZONES: CanonicalChartZone[] = [];
// Keep an omitted optional prop referentially stable. A new [] on every
// render would retrigger the chart-creation effect, which in turn updates
// chart state and can cause React's maximum update-depth loop.
const EMPTY_LIQUIDITY_EVENTS: LiquiditySweepEvent[] = [];

const INDICATOR_LAYERS: ChartLayer[] = ["ema20", "ema50", "ema200", "trend", "rsi", "volume"];

const INDICATOR_OPTIONS: Array<{ layer: ChartLayer; label: string; detail: string }> = [
  { layer: "volume", label: "Volume", detail: "Buyer and seller participation" },
  { layer: "ema20", label: "EMA 20", detail: "Short-term trend" },
  { layer: "ema50", label: "EMA 50", detail: "Medium-term trend" },
  { layer: "ema200", label: "EMA 200", detail: "Long-term trend" },
  { layer: "trend", label: "Auto trend", detail: "Regression trend line" },
  { layer: "rsi", label: "RSI 14 · 60/40", detail: "Momentum in a separate pane" },
];

const LEVEL_TIMEFRAMES: Array<[LevelTimeframe, string]> = [
  ["1m", "M"],
  ["1w", "W"],
  ["1d", "D"],
  ["1h", "1H"],
  ["15m", "15m"],
];
const LEVEL_TIMEFRAME_WEIGHT: Record<LevelTimeframe, number> = {
  "1m": 5,
  "1w": 4,
  "1d": 3,
  "1h": 2,
  "15m": 1,
};

const FOCUS_TIMEFRAMES: Record<LevelTimeframe, LevelTimeframe[]> = {
  "1m": ["1m"],
  "1w": ["1m", "1w"],
  "1d": ["1m", "1w", "1d"],
  "1h": ["1w", "1d", "1h"],
  "15m": ["1d", "1h", "15m"],
};

const DEFAULT_LAYER_VISIBILITY: Record<ChartLayer, boolean> = {
  ema20: false,
  ema50: false,
  ema200: false,
  trend: false,
  rsi: true,
  volume: true,
  support: true,
  resistance: true,
  orderblocks: true,
};

function toTimestamp(value: string): UTCTimestamp {
  return Math.floor(new Date(value).getTime() / 1000) as UTCTimestamp;
}

function emaData(candles: ChartCandle[], period: number) {
  if (candles.length < period) return [];
  const multiplier = 2 / (period + 1);
  let average = candles[0].close;
  return candles.flatMap((candle, index) => {
    average = candle.close * multiplier + average * (1 - multiplier);
    return index < period - 1 ? [] : [{ time: toTimestamp(candle.time), value: average }];
  });
}

function trendData(candles: ChartCandle[]) {
  const sample = candles.slice(-Math.min(80, candles.length));
  if (sample.length < 2) return [];
  const meanX = (sample.length - 1) / 2;
  const meanY = sample.reduce((sum, candle) => sum + candle.close, 0) / sample.length;
  let numerator = 0;
  let denominator = 0;
  sample.forEach((candle, index) => {
    numerator += (index - meanX) * (candle.close - meanY);
    denominator += (index - meanX) ** 2;
  });
  const slope = denominator === 0 ? 0 : numerator / denominator;
  const intercept = meanY - slope * meanX;
  return [
    { time: toTimestamp(sample[0].time), value: intercept },
    { time: toTimestamp(sample.at(-1)!.time), value: intercept + slope * (sample.length - 1) },
  ];
}

function rsiData(candles: ChartCandle[], period = 14) {
  if (candles.length <= period) return [];
  let averageGain = 0;
  let averageLoss = 0;
  for (let index = 1; index <= period; index += 1) {
    const change = candles[index].close - candles[index - 1].close;
    averageGain += Math.max(change, 0);
    averageLoss += Math.max(-change, 0);
  }
  averageGain /= period;
  averageLoss /= period;
  const result: Array<{ time: UTCTimestamp; value: number }> = [];
  const pushRsi = (index: number) => {
    const value = averageLoss === 0 ? (averageGain === 0 ? 50 : 100) : 100 - 100 / (1 + averageGain / averageLoss);
    result.push({ time: toTimestamp(candles[index].time), value });
  };
  pushRsi(period);
  for (let index = period + 1; index < candles.length; index += 1) {
    const change = candles[index].close - candles[index - 1].close;
    averageGain = (averageGain * (period - 1) + Math.max(change, 0)) / period;
    averageLoss = (averageLoss * (period - 1) + Math.max(-change, 0)) / period;
    pushRsi(index);
  }
  return result;
}

function volumeSmaData(candles: ChartCandle[], period = 20) {
  const values: number[] = [];
  let rollingTotal = 0;
  return candles.flatMap((candle) => {
    if (candle.volume == null) return [];
    values.push(candle.volume);
    rollingTotal += candle.volume;
    if (values.length > period) rollingTotal -= values.shift() ?? 0;
    if (values.length < period) return [];
    return [{ time: toTimestamp(candle.time), value: rollingTotal / period }];
  });
}

function formatPrice(value: number) {
  return value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatCandleTime(value: string) {
  return new Date(value).toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function AnalysisCandlestickChart({
  candles,
  label,
  symbol,
  levelMap,
  focusTime,
  liquidityEvents = EMPTY_LIQUIDITY_EVENTS,
  orderBlockPlan,
  developingCandle,
  toolbarLead,
  toolbarStatus,
  canonicalZones = EMPTY_ZONES,
  allowDrawings = true,
  shadeCanonicalZones = false,
}: {
  candles: ChartCandle[];
  label: string;
  symbol: string;
  levelMap?: ProfessionalLevelMap | null;
  focusTime?: string | null;
  liquidityEvents?: LiquiditySweepEvent[];
  orderBlockPlan?: TimeframeOrderBlockPlan | null;
  developingCandle?: ChartCandle | null;
  toolbarLead?: ReactNode;
  toolbarStatus?: ReactNode;
  canonicalZones?: CanonicalChartZone[];
  shadeCanonicalZones?: boolean;
  /** Trend is read-only; Research keeps manual drawing controls. */
  allowDrawings?: boolean;
}) {
  const support = levelMap?.price_plan?.execution_support_zone ?? levelMap?.price_plan?.support_zone;
  const resistance = levelMap?.price_plan?.execution_resistance_zone ?? levelMap?.price_plan?.resistance_zone;
  const demandOrderBlock = orderBlockPlan?.retest_demand;
  const supplyOrderBlock = orderBlockPlan?.nearest_htf_supply;
  const wrapperRef = useRef<HTMLDivElement>(null);
  const toolbarRef = useRef<HTMLDivElement>(null);
  const indicatorButtonRef = useRef<HTMLButtonElement>(null);
  const levelsButtonRef = useRef<HTMLButtonElement>(null);
  const drawButtonRef = useRef<HTMLButtonElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const canonicalBoxRefs = useRef(new Map<string, HTMLDivElement>());
  const supportBoxRef = useRef<HTMLDivElement>(null);
  const resistanceBoxRef = useRef<HTMLDivElement>(null);
  const demandObBoxRef = useRef<HTMLDivElement>(null);
  const supplyObBoxRef = useRef<HTMLDivElement>(null);
  const chartApiRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const volumeAverageSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const rsiSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const candleLookupRef = useRef<Map<number, ChartCandle>>(new Map());
  const [chartApi, setChartApi] = useState<IChartApi | null>(null);
  const [seriesApi, setSeriesApi] = useState<ISeriesApi<"Candlestick"> | null>(null);
  const [drawingContainer, setDrawingContainer] = useState<HTMLDivElement | null>(null);
  const [layers, setLayers] = useState(() => shadeCanonicalZones ? { ...DEFAULT_LAYER_VISIBILITY, rsi: false, volume: false } : DEFAULT_LAYER_VISIBILITY);
  const [levelMode, setLevelMode] = useState<LevelMode>("focus");
  const [openMenu, setOpenMenu] = useState<OpenMenu>(null);
  const [levelTimeframes, setLevelTimeframes] = useState<Record<LevelTimeframe, boolean>>({
    "1m": true,
    "1w": true,
    "1d": true,
    "1h": true,
    "15m": true,
  });
  const [themeRevision, setThemeRevision] = useState(0);
  const [hoveredCandle, setHoveredCandle] = useState<ChartCandle | null>(null);
  const displayCandles = useMemo(
    () => developingCandle ? [...candles, developingCandle] : candles,
    [candles, developingCandle],
  );
  const recent = useMemo(() => displayCandles.slice(-10).reverse(), [displayCandles]);
  const displayedCandle = hoveredCandle ?? developingCandle ?? candles.at(-1)!;
  const displayedState = displayedCandle.state ?? "CONFIRMED";
  const candleDirection = displayedCandle.close >= displayedCandle.open ? "bullish" : "bearish";
  const drawingTimestampForDate = useCallback((date: string) => {
    const matchingCandle = candles.find((candle) => candle.time.slice(0, 10) === date);
    return matchingCandle ? Number(toTimestamp(matchingCandle.time)) : null;
  }, [candles]);
  const { activeTool, setActiveTool, selectedId, deleteSelected, persistence } = useDrawingTools({
    chart: chartApi,
    series: seriesApi,
    container: drawingContainer,
    symbol,
    timeframe: label,
    chartContext: "chart_intelligence",
    timeEncoding: "timestamp",
    timestampForBusinessDate: drawingTimestampForDate,
  });
  const activeIndicatorCount = INDICATOR_LAYERS.filter((layer) => layers[layer]).length;
  const isPlainChart = INDICATOR_LAYERS.every((layer) => !layers[layer]) && levelMode === "off";
  const visibleTimeframeLevels = useMemo(
    () => Object.entries(levelMap?.timeframe_levels ?? {}).flatMap(([timeframe, group]) => (
      levelTimeframes[timeframe as LevelTimeframe] ? group.levels : []
    )),
    [levelMap?.timeframe_levels, levelTimeframes]
  );
  const collapsedTimeframeLevels = useMemo(() => {
    const groups: Array<{
      center: number;
      role: "support" | "resistance";
      hierarchy: "MAJOR" | "TACTICAL" | "DEVELOPING";
      confirmation_state: "CONFIRMED" | "DEVELOPING";
      timeframes: LevelTimeframe[];
      anchorTimeframe: LevelTimeframe;
    }> = [];
    for (const level of [...visibleTimeframeLevels].sort((a, b) => a.center - b.center)) {
      const existing = groups.find((group) => (
        group.role === level.role && Math.abs(group.center - level.center) / level.center * 100 <= 0.35
      ));
      if (!existing) {
        groups.push({
          center: level.center,
          role: level.role,
          hierarchy: level.hierarchy,
          confirmation_state: level.confirmation_state,
          timeframes: [level.timeframe],
          anchorTimeframe: level.timeframe,
        });
        continue;
      }
      if (!existing.timeframes.includes(level.timeframe)) existing.timeframes.push(level.timeframe);
      if (LEVEL_TIMEFRAME_WEIGHT[level.timeframe] > LEVEL_TIMEFRAME_WEIGHT[existing.anchorTimeframe]) {
        existing.anchorTimeframe = level.timeframe;
        existing.center = level.center;
      }
      if (level.hierarchy === "MAJOR") existing.hierarchy = "MAJOR";
      if (level.confirmation_state === "CONFIRMED") existing.confirmation_state = "CONFIRMED";
    }
    return groups;
  }, [visibleTimeframeLevels]);
  const focusTimeframeLevels = useMemo(() => {
    const groups = levelMap?.timeframe_levels;
    if (!groups) return [];
    const selectedTimeframe = label as LevelTimeframe;
    const candidates = FOCUS_TIMEFRAMES[selectedTimeframe].flatMap((timeframe) => {
      const group = groups[timeframe];
      return [group.nearest_support, group.nearest_resistance].filter(Boolean) as TimeframePriceLevel[];
    });
    const selected: TimeframePriceLevel[] = [];
    for (const role of ["support", "resistance"] as const) {
      const roleLevels = candidates
        .filter((level) => level.role === role)
        .sort((a, b) => a.distance_pct - b.distance_pct);
      for (const level of roleLevels) {
        const duplicate = selected.some((item) => (
          item.role === role && Math.abs(item.center - level.center) / level.center * 100 <= 0.35
        ));
        if (!duplicate) selected.push(level);
        if (selected.filter((item) => item.role === role).length === 2) break;
      }
    }
    return selected;
  }, [label, levelMap?.timeframe_levels]);

  const releaseDrawingBindings = () => {
    setChartApi(null);
    setSeriesApi(null);
    setDrawingContainer(null);
  };

  const toggleLayer = (layer: ChartLayer) => {
    setActiveTool(null);
    releaseDrawingBindings();
    setLayers((current) => ({ ...current, [layer]: !current[layer] }));
  };

  const setIndicators = (mode: "core" | "all" | "none") => {
    setActiveTool(null);
    releaseDrawingBindings();
    setLayers((current) => ({
      ...current,
      ...Object.fromEntries(INDICATOR_LAYERS.map((layer) => [layer, mode === "all" || (mode === "core" && ["rsi", "volume"].includes(layer))])),
    } as Record<ChartLayer, boolean>));
  };

  const setLevelsDisplay = (mode: LevelMode) => {
    setActiveTool(null);
    releaseDrawingBindings();
    setLevelMode(mode);
  };

  const toggleLevelTimeframe = (timeframe: LevelTimeframe) => {
    setActiveTool(null);
    releaseDrawingBindings();
    setLevelTimeframes((current) => ({ ...current, [timeframe]: !current[timeframe] }));
  };

  const downloadScreenshot = () => {
    const chart = chartApiRef.current;
    if (!chart) return;
    const link = document.createElement("a");
    link.download = `${symbol}_${label}_TradON.png`;
    link.href = chart.takeScreenshot().toDataURL("image/png");
    link.click();
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else if (wrapperRef.current) void wrapperRef.current.requestFullscreen();
  };

  const zoomChart = (factor: number) => {
    const chart = chartApiRef.current;
    const range = chart?.timeScale().getVisibleLogicalRange();
    if (!chart || !range) return;
    const center = (range.from + range.to) / 2;
    const halfWidth = ((range.to - range.from) / 2) * factor;
    chart.timeScale().setVisibleLogicalRange({ from: center - halfWidth, to: center + halfWidth });
  };

  const toggleMenu = (menu: Exclude<OpenMenu, null>) => {
    setOpenMenu((current) => current === menu ? null : menu);
  };

  useEffect(() => {
    if (!openMenu) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (!toolbarRef.current?.contains(event.target as Node)) setOpenMenu(null);
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const trigger = openMenu === "indicators" ? indicatorButtonRef.current : openMenu === "levels" ? levelsButtonRef.current : drawButtonRef.current;
      setOpenMenu(null);
      trigger?.focus();
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [openMenu]);

  useEffect(() => {
    const observer = new MutationObserver(() => {
      setChartApi(null);
      setSeriesApi(null);
      setDrawingContainer(null);
      setThemeRevision((revision) => revision + 1);
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || candles.length === 0) return;
    const rootStyles = getComputedStyle(document.documentElement);
    const token = (name: string) => rootStyles.getPropertyValue(name).trim();
    const withAlpha = (color: string, alpha: number) => {
      const hex = color.match(/^#([0-9a-f]{6})$/i)?.[1];
      if (!hex) return color;
      const red = Number.parseInt(hex.slice(0, 2), 16);
      const green = Number.parseInt(hex.slice(2, 4), 16);
      const blue = Number.parseInt(hex.slice(4, 6), 16);
      return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
    };
    const chartHeight = container.clientWidth < 640 ? 480 : 520;
    const chart = createChart(container, {
      width: container.clientWidth,
      height: chartHeight,
      layout: {
        background: { type: ColorType.Solid, color: token("--color-surface") },
        textColor: token("--color-text-muted"),
        panes: {
          enableResize: false,
          separatorColor: "transparent",
          separatorHoverColor: "transparent",
        },
      },
      grid: {
        vertLines: { color: token("--color-border") },
        horzLines: { color: token("--color-border") },
      },
      rightPriceScale: { borderColor: token("--color-border-strong") },
      timeScale: { borderColor: token("--color-border-strong"), timeVisible: true },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: true },
    });
    chartApiRef.current = chart;
    const series = chart.addSeries(CandlestickSeries, {
      upColor: token("--chart-candle-up"),
      downColor: token("--chart-candle-down"),
      wickUpColor: token("--chart-candle-up"),
      wickDownColor: token("--chart-candle-down"),
      borderVisible: false,
    });
    candleSeriesRef.current = series;
    series.setData(
      candles.map((candle) => ({
        time: toTimestamp(candle.time),
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
      }))
    );
    // Lightweight Charts does not include price-line values in its automatic
    // scale. Keep valid structural S/R visible even when a Monthly level is
    // outside the candle body's immediate range, without drawing extra lines.
    const structuralPrices = canonicalZones
      .filter((zone) => zone.role === "support" || zone.role === "resistance")
      .flatMap((zone) => [zone.lower, zone.upper]);
    if (structuralPrices.length > 0 && candles.length > 1) {
      const firstTime = toTimestamp(candles[0].time);
      const lastTime = toTimestamp(candles.at(-1)!.time);
      for (const price of [Math.min(...structuralPrices), Math.max(...structuralPrices)]) {
        const scaleAnchor = chart.addSeries(LineSeries, {
          color: "rgba(0, 0, 0, 0)",
          lineWidth: 1,
          crosshairMarkerVisible: false,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        scaleAnchor.setData([{ time: firstTime, value: price }, { time: lastTime, value: price }]);
      }
    }
    const candleTimestamps = new Set(candles.map((candle) => Number(toTimestamp(candle.time))));
    const eventMarkers: SeriesMarker<UTCTimestamp>[] = liquidityEvents.flatMap((event) => {
      const markers: SeriesMarker<UTCTimestamp>[] = [];
      const sweepTime = toTimestamp(event.sweep_at);
      const confirmationTime = toTimestamp(event.confirmed_at);
      if (candleTimestamps.has(Number(sweepTime))) {
        markers.push({
          time: sweepTime,
          position: event.direction === "bullish" ? "belowBar" : "aboveBar",
          shape: event.direction === "bullish" ? "arrowUp" : "arrowDown",
          color: token(event.direction === "bullish" ? "--color-positive" : "--color-warning"),
          text: `${event.side.toUpperCase()} LIQ SWEEP`,
          size: 1.2,
        });
      }
      if (candleTimestamps.has(Number(confirmationTime))) {
        markers.push({
          time: confirmationTime,
          position: event.direction === "bullish" ? "belowBar" : "aboveBar",
          shape: "circle",
          color: token("--color-info"),
          text: "CONF",
          size: 0.8,
        });
      }
      if (event.invalidated_at) {
        const invalidationTime = toTimestamp(event.invalidated_at);
        if (candleTimestamps.has(Number(invalidationTime))) {
          markers.push({
            time: invalidationTime,
            position: event.direction === "bullish" ? "belowBar" : "aboveBar",
            shape: "square",
            color: token("--color-negative"),
            text: "INVALID",
            size: 0.8,
          });
        }
      }
      return markers;
    }).sort((left, right) => Number(left.time) - Number(right.time));
    createSeriesMarkers(series, eventMarkers);
    candleLookupRef.current = new Map(candles.map((candle) => [Number(toTimestamp(candle.time)), candle]));
    let hoverAnimationFrame: number | null = null;
    const handleCrosshairMove = (parameter: { time?: unknown; point?: { x: number; y: number } }) => {
      const isInsideChart = parameter.point
        && parameter.point.x >= 0
        && parameter.point.y >= 0
        && parameter.point.x <= container.clientWidth
        && parameter.point.y <= container.clientHeight;
      const nextCandle = isInsideChart && typeof parameter.time === "number"
        ? candleLookupRef.current.get(parameter.time) ?? null
        : null;
      if (hoverAnimationFrame !== null) cancelAnimationFrame(hoverAnimationFrame);
      hoverAnimationFrame = requestAnimationFrame(() => {
        hoverAnimationFrame = null;
        setHoveredCandle((current) => current?.time === nextCandle?.time ? current : nextCandle);
      });
    };
    chart.subscribeCrosshairMove(handleCrosshairMove);
    setChartApi(chart);
    setSeriesApi(series);
    setDrawingContainer(container);

    const movingAverages = [
      { period: 20, layer: "ema20" as const, color: token("--chart-ema20"), width: 2 as const },
      { period: 50, layer: "ema50" as const, color: token("--chart-ema50"), width: 2 as const },
      { period: 200, layer: "ema200" as const, color: token("--chart-ema200"), width: 2 as const },
    ];
    movingAverages.filter(({ layer }) => layers[layer]).forEach(({ period, color, width }) => {
      const averageSeries = chart.addSeries(LineSeries, {
        color,
        lineWidth: width,
        priceLineVisible: false,
        lastValueVisible: false,
        title: `EMA ${period}`,
      });
      averageSeries.setData(emaData(candles, period));
    });

    if (layers.trend) {
      const autoTrend = chart.addSeries(LineSeries, {
        color: token("--chart-trend"),
        lineWidth: 2,
        lineStyle: LineStyle.Dotted,
        priceLineVisible: false,
        lastValueVisible: false,
        title: "AUTO TREND",
      });
      autoTrend.setData(trendData(candles));
    }

    const calculatedRsi = rsiData(candles);
    let nextPaneIndex = 1;
    if (layers.rsi && calculatedRsi.length > 0) {
      const rsiSeries = chart.addSeries(LineSeries, {
        color: token("--chart-rsi"),
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: true,
        title: "RSI 14",
      }, nextPaneIndex);
      rsiSeriesRef.current = rsiSeries;
      rsiSeries.setData(calculatedRsi);
      rsiSeries.createPriceLine({ price: 60, color: token("--chart-rsi-upper"), lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "RSI UPPER 60" });
      rsiSeries.createPriceLine({ price: 40, color: token("--chart-rsi-lower"), lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "RSI LOWER 40" });
      const rsiBounds = chart.addSeries(LineSeries, {
        color: "rgba(0, 0, 0, 0)",
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
      }, nextPaneIndex);
      rsiBounds.setData([
        { time: calculatedRsi[0].time, value: 0 },
        { time: calculatedRsi.at(-1)!.time, value: 100 },
      ]);
      chart.panes()[nextPaneIndex]?.setStretchFactor(1.6);
      nextPaneIndex += 1;
    }

    if (layers.volume && candles.some((candle) => candle.volume != null)) {
      const volumeSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: "volume" },
        priceLineVisible: false,
        lastValueVisible: false,
        title: "VOLUME",
      }, nextPaneIndex);
      volumeSeriesRef.current = volumeSeries;
      volumeSeries.setData(candles.flatMap((candle) => candle.volume == null ? [] : [{
        time: toTimestamp(candle.time),
        value: candle.volume,
        color: candle.close >= candle.open
          ? withAlpha(token("--chart-volume-up"), 0.5)
          : withAlpha(token("--chart-volume-down"), 0.5),
      }]));
      const volumeAverage = volumeSmaData(candles);
      if (volumeAverage.length > 0) {
        const volumeAverageSeries = chart.addSeries(LineSeries, {
          color: token("--chart-volume-ma"),
          lineWidth: 3,
          priceLineVisible: false,
          lastValueVisible: true,
          title: "VOL MA 20",
        }, nextPaneIndex);
        volumeAverageSeriesRef.current = volumeAverageSeries;
        volumeAverageSeries.setData(volumeAverage);
      }
      chart.panes()[nextPaneIndex]?.setStretchFactor(1.3);
    }
    chart.panes()[0]?.setStretchFactor(6.4);
    const timeframeColors: Record<LevelTimeframe, string> = {
      "1m": token("--chart-level-monthly"),
      "1w": token("--chart-level-weekly"),
      "1d": token("--chart-level-daily"),
      "1h": token("--chart-level-hourly"),
      "15m": token("--chart-level-intraday"),
    };
    if (levelMode !== "off") {
      for (const zone of canonicalZones) {
        if ((zone.role === "support" && !layers.support) || (zone.role === "resistance" && !layers.resistance) || (["orderblock", "fvg"].includes(zone.role) && !layers.orderblocks)) continue;
        const color = zone.timeframe
          ? timeframeColors[zone.timeframe]
          : token(zone.role === "support" ? "--color-positive" : zone.role === "resistance" ? "--color-negative" : "--color-info");
        const prices = shadeCanonicalZones || levelMode === "all" ? [zone.lower, zone.upper] : [(zone.lower + zone.upper) / 2];
        for (const price of prices) series.createPriceLine({
          price,
          color,
          lineWidth: zone.role === "support" || zone.role === "resistance" ? 2 : 1,
          lineStyle: zone.role === "support" ? LineStyle.Solid : LineStyle.Dashed,
          axisLabelVisible: false,
          title: "",
        });
      }
    }
    if (levelMode === "all") {
      const timeframeLabels = Object.fromEntries(LEVEL_TIMEFRAMES) as Record<LevelTimeframe, string>;
      for (const level of collapsedTimeframeLevels) {
        if (
          (level.role === "support" && !layers.support)
          || (level.role === "resistance" && !layers.resistance)
        ) continue;
        const developing = level.confirmation_state === "DEVELOPING";
        series.createPriceLine({
          price: level.center,
          color: withAlpha(
            timeframeColors[level.anchorTimeframe],
            developing ? 0.55 : level.hierarchy === "MAJOR" ? 0.95 : 0.72
          ),
          lineWidth: level.hierarchy === "MAJOR" ? 2 : 1,
          lineStyle: developing
            ? LineStyle.Dotted
            : level.role === "support" ? LineStyle.Solid : LineStyle.Dashed,
          axisLabelVisible: developing || level.hierarchy === "MAJOR" || level.timeframes.length > 1,
          title: `${level.timeframes.map((timeframe) => timeframeLabels[timeframe]).join("+")} · ${level.role === "support" ? "S" : "R"} · ${developing ? "DEV" : level.hierarchy}`,
        });
      }
    } else if (levelMode === "focus") {
      const fallbackZones = focusTimeframeLevels.length > 0 ? [] : [
        levelMap?.price_plan?.execution_support_zone ?? levelMap?.support?.tactical,
        levelMap?.price_plan?.execution_resistance_zone ?? levelMap?.resistance?.tactical,
      ].filter(Boolean) as ProfessionalPriceZone[];
      const focusZones = [...focusTimeframeLevels, ...fallbackZones];
      const timeframeLabels = Object.fromEntries(LEVEL_TIMEFRAMES) as Record<LevelTimeframe, string>;
      for (const zone of focusZones) {
        if (
          (zone.role === "support" && !layers.support)
          || (zone.role === "resistance" && !layers.resistance)
        ) continue;
        const timeframe = "timeframe" in zone ? zone.timeframe : null;
        const color = timeframe
          ? timeframeColors[timeframe]
          : token(zone.role === "support" ? "--chart-support" : "--chart-resistance");
        const developing = zone.confirmation_state === "DEVELOPING" || ("state" in zone && zone.state === "WATCH");
        const title = `${timeframe ? timeframeLabels[timeframe] : "EXEC"} · ${zone.role === "support" ? "S" : "R"}${developing ? " · DEV" : zone.hierarchy === "MAJOR" ? " · MAJOR" : ""}`;
        series.createPriceLine({
          price: zone.center,
          color,
          lineWidth: zone.hierarchy === "MAJOR" ? 3 : 2,
          lineStyle: developing ? LineStyle.Dotted : zone.role === "support" ? LineStyle.Solid : LineStyle.Dashed,
          axisLabelVisible: true,
          title,
        });
        series.createPriceLine({ price: zone.lower, color: withAlpha(color, 0.55), lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: "" });
        series.createPriceLine({ price: zone.upper, color: withAlpha(color, 0.55), lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: "" });
      }
    }
    if (levelMode !== "off") {
      const projections = levelMode === "all"
        ? levelMap?.price_plan?.projection_targets ?? []
        : levelMap?.price_plan?.major_resistance_zone == null
          ? (levelMap?.price_plan?.projection_targets ?? []).slice(0, 1)
          : [];
      for (const projection of projections) {
        series.createPriceLine({
          price: projection.price,
          color: token("--chart-projection"),
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: `ATR +${projection.atr_multiple} · projection`,
        });
      }
    }

    if (levelMode !== "off" && layers.orderblocks) {
      if (demandOrderBlock) {
        series.createPriceLine({
          price: demandOrderBlock.midpoint,
          color: token("--chart-support"),
          lineWidth: 2,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: `${demandOrderBlock.source_timeframe.toUpperCase()} · DEMAND OB 50%`,
        });
      }
      if (supplyOrderBlock) {
        series.createPriceLine({
          price: supplyOrderBlock.midpoint,
          color: token("--chart-resistance"),
          lineWidth: 2,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: `${supplyOrderBlock.source_timeframe.toUpperCase()} · SUPPLY OB 50%`,
        });
      }
    }

    const positionZone = (zone: { lower: number; upper: number } | null | undefined, element: HTMLDivElement | null, visible: boolean) => {
      if (!element) return;
      if (!zone || !visible) {
        element.hidden = true;
        return;
      }
      const top = series.priceToCoordinate(zone.upper);
      const bottom = series.priceToCoordinate(zone.lower);
      if (top == null || bottom == null) {
        element.hidden = true;
        return;
      }
      element.hidden = false;
      element.style.top = `${Math.min(top, bottom)}px`;
      element.style.height = `${Math.max(3, Math.abs(bottom - top))}px`;
    };
    let disposed = false;
    const positionZones = () => {
      if (disposed) return;
      for (const zone of canonicalZones) {
        const visible = shadeCanonicalZones && levelMode !== "off" && (zone.role === "support" ? layers.support : zone.role === "resistance" ? layers.resistance : layers.orderblocks);
        positionZone(zone, canonicalBoxRefs.current.get(zone.id) ?? null, visible);
      }
      positionZone(support, supportBoxRef.current, layers.support && levelMode !== "off");
      positionZone(resistance, resistanceBoxRef.current, layers.resistance && levelMode !== "off");
      positionZone(
        demandOrderBlock ? { lower: demandOrderBlock.low, upper: demandOrderBlock.high } : null,
        demandObBoxRef.current,
        layers.orderblocks && levelMode !== "off",
      );
      positionZone(
        supplyOrderBlock ? { lower: supplyOrderBlock.low, upper: supplyOrderBlock.high } : null,
        supplyObBoxRef.current,
        layers.orderblocks && levelMode !== "off",
      );
    };
    let zoneAnimationFrame: number | null = null;
    const schedulePositionZones = () => {
      if (disposed) return;
      if (zoneAnimationFrame !== null) cancelAnimationFrame(zoneAnimationFrame);
      zoneAnimationFrame = requestAnimationFrame(() => {
        zoneAnimationFrame = null;
        positionZones();
      });
    };

    chart.timeScale().fitContent();
    if (focusTime) {
      const focusTimestamp = Number(toTimestamp(focusTime));
      const focusIndex = candles.findIndex((candle) => Number(toTimestamp(candle.time)) === focusTimestamp);
      if (focusIndex >= 0) {
        chart.timeScale().setVisibleLogicalRange({
          from: Math.max(-0.5, focusIndex - 12),
          to: Math.min(candles.length - 0.5, focusIndex + 18),
        });
      }
    }
    schedulePositionZones();
    container.addEventListener("pointermove", schedulePositionZones);
    container.addEventListener("wheel", schedulePositionZones);
    chart.timeScale().subscribeVisibleLogicalRangeChange(positionZones);
    const observer = new ResizeObserver(() => {
      if (disposed) return;
      const nextHeight = container.clientWidth < 640 ? 480 : 520;
      chart.resize(container.clientWidth, nextHeight);
      schedulePositionZones();
    });
    observer.observe(container);
    return () => {
      disposed = true;
      observer.disconnect();
      container.removeEventListener("pointermove", schedulePositionZones);
      container.removeEventListener("wheel", schedulePositionZones);
      if (zoneAnimationFrame !== null) cancelAnimationFrame(zoneAnimationFrame);
      if (hoverAnimationFrame !== null) cancelAnimationFrame(hoverAnimationFrame);
      chart.unsubscribeCrosshairMove(handleCrosshairMove);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(positionZones);
      chartApiRef.current = null;
      candleSeriesRef.current = null;
      volumeSeriesRef.current = null;
      volumeAverageSeriesRef.current = null;
      rsiSeriesRef.current = null;
      candleLookupRef.current = new Map();
      setChartApi(null);
      setSeriesApi(null);
      setDrawingContainer(null);
      chart.remove();
    };
  }, [candles, canonicalZones, shadeCanonicalZones, collapsedTimeframeLevels, demandOrderBlock, focusTime, focusTimeframeLevels, layers, levelMap, levelMode, liquidityEvents, resistance, supplyOrderBlock, support, themeRevision]);

  useEffect(() => {
    const candleSeries = candleSeriesRef.current;
    if (!candleSeries) return;
    const rootStyles = getComputedStyle(document.documentElement);
    const token = (name: string) => rootStyles.getPropertyValue(name).trim();
    const withAlpha = (color: string, alpha: number) => {
      const hex = color.match(/^#([0-9a-f]{6})$/i)?.[1];
      if (!hex) return color;
      const red = Number.parseInt(hex.slice(0, 2), 16);
      const green = Number.parseInt(hex.slice(2, 4), 16);
      const blue = Number.parseInt(hex.slice(4, 6), 16);
      return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
    };
    candleLookupRef.current = new Map(candles.map((candle) => [Number(toTimestamp(candle.time)), candle]));

    if (!developingCandle) {
      candleSeries.setData(candles.map((candle) => ({
        time: toTimestamp(candle.time),
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
      })));
      volumeSeriesRef.current?.setData(candles.flatMap((candle) => candle.volume == null ? [] : [{
        time: toTimestamp(candle.time),
        value: candle.volume,
        color: candle.close >= candle.open
          ? withAlpha(token("--chart-volume-up"), 0.5)
          : withAlpha(token("--chart-volume-down"), 0.5),
      }]));
      rsiSeriesRef.current?.setData(rsiData(candles));
      volumeAverageSeriesRef.current?.setData(volumeSmaData(candles));
      return;
    }

    const time = toTimestamp(developingCandle.time);
    candleSeries.update({
      time,
      open: developingCandle.open,
      high: developingCandle.high,
      low: developingCandle.low,
      close: developingCandle.close,
    });
    candleLookupRef.current.set(Number(time), developingCandle);
    if (developingCandle.volume != null) {
      volumeSeriesRef.current?.update({
        time,
        value: developingCandle.volume,
        color: developingCandle.close >= developingCandle.open
          ? withAlpha(token("--chart-volume-up"), 0.72)
          : withAlpha(token("--chart-volume-down"), 0.72),
      });
    }
    const liveRsi = rsiData([...candles, developingCandle]).at(-1);
    if (liveRsi) rsiSeriesRef.current?.update(liveRsi);
    const liveVolumeAverage = volumeSmaData([...candles, developingCandle]).at(-1);
    if (liveVolumeAverage) volumeAverageSeriesRef.current?.update(liveVolumeAverage);
  }, [candles, developingCandle, seriesApi]);

  if (candles.length === 0) {
    return <p className={styles.emptyState}>No verified candles are available for this timeframe.</p>;
  }

  return (
    <div ref={wrapperRef} className={styles.chartWorkspace}>
      <div ref={toolbarRef} className={styles.chartCommandBar} aria-label="Chart controls">
        {toolbarLead}
        <div className={styles.chartMenuCluster}>
          <div className={styles.chartMenu}>
            <button ref={indicatorButtonRef} type="button" className={styles.commandButton} aria-haspopup="true" aria-expanded={openMenu === "indicators"} aria-controls="indicator-menu" onClick={() => toggleMenu("indicators")}>
              <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 4v12M10 2v16M16 6v8M2 8h4M8 6h4M14 10h4" /></svg>
              <span>Indicators</span><small>{activeIndicatorCount}</small><span className={styles.commandChevron} aria-hidden="true">⌄</span>
            </button>
            {openMenu === "indicators" && (
              <div id="indicator-menu" className={styles.toolPopover} data-align="left" aria-label="Indicator visibility">
                <div className={styles.popoverHeading}><div><strong>Indicators</strong><span>RSI and Volume MA 20 are the default</span></div><button type="button" aria-label="Close indicator menu" onClick={() => setOpenMenu(null)}>×</button></div>
                <div className={styles.popoverPresets} role="group" aria-label="Indicator presets">
                  <button type="button" onClick={() => setIndicators("core")}>RSI + Volume</button>
                  <button type="button" onClick={() => setIndicators("all")}>Show all</button>
                  <button type="button" onClick={() => setIndicators("none")}>Hide all</button>
                </div>
                <div className={styles.indicatorMenuList}>
                  {INDICATOR_OPTIONS.map((option) => (
                    <button key={option.layer} type="button" data-role={option.layer} aria-pressed={layers[option.layer]} onClick={() => toggleLayer(option.layer)}>
                      <span className={styles.indicatorSwatch} aria-hidden="true" />
                      <span><strong>{option.label}</strong><small>{option.detail}</small></span>
                      <span className={styles.toggleTrack} aria-hidden="true"><span /></span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
          {(levelMap?.timeframe_levels || canonicalZones.length > 0) && (
            <div className={styles.chartMenu}>
              <button ref={levelsButtonRef} type="button" className={styles.commandButton} aria-haspopup="true" aria-expanded={openMenu === "levels"} aria-controls="levels-menu" onClick={() => toggleMenu("levels")}>
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 5h16M5 10h13M2 15h11" /></svg>
                <span>Levels</span><small>{levelMode === "focus" ? "Focus" : levelMode === "all" ? "All" : "Off"}</small><span className={styles.commandChevron} aria-hidden="true">⌄</span>
              </button>
              {openMenu === "levels" && (
                <div id="levels-menu" className={styles.toolPopover} data-align="left" aria-label="Support and resistance level settings">
                  <div className={styles.popoverHeading}><div><strong>Price levels</strong><span>Focus keeps the decision chart readable</span></div><button type="button" aria-label="Close levels menu" onClick={() => setOpenMenu(null)}>×</button></div>
                  <div className={styles.levelModeGrid} role="group" aria-label="Level display mode">
                    <button type="button" aria-pressed={levelMode === "focus"} onClick={() => setLevelsDisplay("focus")}><strong>Focus</strong><small>Nearest and major zones</small></button>
                    <button type="button" aria-pressed={levelMode === "all"} onClick={() => setLevelsDisplay("all")}><strong>All</strong><small>{canonicalZones.length || collapsedTimeframeLevels.length} zones / levels</small></button>
                    <button type="button" aria-pressed={levelMode === "off"} onClick={() => setLevelsDisplay("off")}><strong>Off</strong><small>Hide every level</small></button>
                  </div>
                  <div className={styles.zoneToggleGrid} role="group" aria-label="Zone visibility">
                    {(support || canonicalZones.some(z => z.role === "support")) && <button type="button" data-role="support" aria-pressed={layers.support} onClick={() => toggleLayer("support")}><span aria-hidden="true" />Support zones</button>}
                    {(resistance || canonicalZones.some(z => z.role === "resistance")) && <button type="button" data-role="resistance" aria-pressed={layers.resistance} onClick={() => toggleLayer("resistance")}><span aria-hidden="true" />Resistance zones</button>}
                    {(demandOrderBlock || supplyOrderBlock || canonicalZones.some(z => z.role === "orderblock" || z.role === "fvg")) && <button type="button" data-role="orderblocks" aria-pressed={layers.orderblocks} onClick={() => toggleLayer("orderblocks")}><span aria-hidden="true" />Order blocks / FVG</button>}
                  </div>
                  <div className={styles.levelTimeframeSection} hidden={canonicalZones.length > 0} aria-hidden={levelMode !== "all"}>
                    <span>Timeframes in All mode</span>
                    <div className={styles.timeframeLevelFilters} role="group" aria-label="Visible level timeframes">
                      {LEVEL_TIMEFRAMES.map(([timeframe, shortLabel]) => (
                        <button key={timeframe} type="button" data-timeframe={timeframe} aria-pressed={levelTimeframes[timeframe]} disabled={levelMode !== "all"} onClick={() => toggleLevelTimeframe(timeframe)}>{shortLabel}</button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
          {allowDrawings && <div className={styles.chartMenu}>
            <button ref={drawButtonRef} type="button" className={styles.commandButton} aria-haspopup="true" aria-expanded={openMenu === "draw"} aria-controls="drawing-menu" onClick={() => toggleMenu("draw")}>
              <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m4 16 1-4L14 3l3 3-9 9-4 1ZM12.5 4.5l3 3" /></svg>
              <span>Draw</span><small>{activeTool ? "Active" : "Tools"}</small><span className={styles.commandChevron} aria-hidden="true">⌄</span>
            </button>
            {openMenu === "draw" && (
              <div id="drawing-menu" className={styles.toolPopover} data-align="left" aria-label="Drawing tools">
                <div className={styles.popoverHeading}><div><strong>Drawing tools</strong><span>Mark your own trade structure</span></div><button type="button" aria-label="Close drawing menu" onClick={() => setOpenMenu(null)}>×</button></div>
                <div className={styles.drawingActions}>
                  <DrawingToolbar
                    activeTool={activeTool}
                    onSetActiveTool={(tool) => {
                      setActiveTool(tool);
                      setOpenMenu(null);
                    }}
                    selectedId={selectedId}
                    onDeleteSelected={deleteSelected}
                  />
                </div>
              </div>
            )}
          </div>}
        </div>
        <div className={styles.chartUtilityActions}>
          <button type="button" title="Zoom out" aria-label="Zoom out" onClick={() => zoomChart(1.25)}><span aria-hidden="true">−</span></button>
          <button type="button" title="Fit all candles" onClick={() => chartApiRef.current?.timeScale().fitContent()}><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 3H3v4M13 3h4v4M7 17H3v-4M13 17h4v-4" /></svg><span>Auto-fit</span></button>
          <button type="button" title="Zoom in" aria-label="Zoom in" onClick={() => zoomChart(0.8)}><span aria-hidden="true">+</span></button>
          <button type="button" title="Download chart screenshot" onClick={downloadScreenshot}><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 6h3l1-2h6l1 2h3v10H3V6Z" /><circle cx="10" cy="11" r="3" /></svg><span>Screenshot</span></button>
          <button type="button" title="Open chart fullscreen" onClick={toggleFullscreen}><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 3H3v4M13 3h4v4M7 17H3v-4M13 17h4v-4" /></svg><span>Fullscreen</span></button>
        </div>
        {toolbarStatus}
        {allowDrawings && <DrawingPersistenceStatus persistence={persistence} />}
      </div>
      {allowDrawings && (activeTool || isPlainChart) && (
        <p className={styles.drawingHint} role="status">
          {activeTool ? `${activeTool.replaceAll("_", " ")} selected — choose ${activeTool === "horizontal_line" ? "one point" : "two points"} on the price pane.` : "Plain price view is active. Open Indicators or Levels whenever you need them."}
        </p>
      )}
      <div className={styles.chartStage}>
        <div
          className={styles.ohlcvReadout}
          data-direction={candleDirection}
          data-mode={hoveredCandle ? "hover" : "latest"}
          data-state={displayedState.toLowerCase()}
          aria-label={`${displayedState === "DEVELOPING" ? "Developing" : hoveredCandle ? "Selected confirmed" : "Latest confirmed"} candle. Open ${formatPrice(displayedCandle.open)}, high ${formatPrice(displayedCandle.high)}, low ${formatPrice(displayedCandle.low)}, close ${formatPrice(displayedCandle.close)}, volume ${displayedCandle.volume?.toLocaleString("en-IN") ?? "not available"}.`}
        >
          <div className={styles.ohlcvTimestamp}>
            <span>{displayedState === "DEVELOPING" ? "Live" : hoveredCandle ? "Cursor" : "Confirmed"} · {formatCandleTime(displayedCandle.time)}</span>
            <strong>{displayedState === "DEVELOPING" ? "DEV" : candleDirection === "bullish" ? "Bull" : "Bear"}</strong>
          </div>
          <dl>
            <div><dt>O</dt><dd>{formatPrice(displayedCandle.open)}</dd></div>
            <div><dt>H</dt><dd>{formatPrice(displayedCandle.high)}</dd></div>
            <div><dt>L</dt><dd>{formatPrice(displayedCandle.low)}</dd></div>
            <div><dt>C</dt><dd>{formatPrice(displayedCandle.close)}</dd></div>
            <div><dt>Vol</dt><dd>{displayedCandle.volume?.toLocaleString("en-IN") ?? "—"}</dd></div>
          </dl>
        </div>
        <div
          ref={containerRef}
          className={styles.chartCanvas}
          role="img"
          aria-label={`${label} candlestick chart with ${candles.length} confirmed candles${developingCandle ? " and one separately labelled developing candle" : ""}. ${isPlainChart ? "Plain price view" : "Selected indicators and price zones are shown"}. ${allowDrawings ? "Manual drawing tools are available." : "Support and resistance zones are read-only."} Latest displayed close ${displayedCandle.close}.`}
        />
        {shadeCanonicalZones && canonicalZones.map(zone => <div key={zone.id}
          ref={element => { if (element) canonicalBoxRefs.current.set(zone.id, element); else canonicalBoxRefs.current.delete(zone.id); }}
          className={styles.priceZoneBox} data-role={zone.role} hidden aria-hidden="true">
          <span>{zone.label} · {formatPrice(zone.lower)}–{formatPrice(zone.upper)}</span>
        </div>)}
        <div ref={supportBoxRef} className={styles.priceZoneBox} data-role="support" aria-hidden="true"><span>BUY REACTION ZONE</span></div>
        <div ref={resistanceBoxRef} className={styles.priceZoneBox} data-role="resistance" aria-hidden="true"><span>SELL / SUPPLY ZONE</span></div>
        <div ref={demandObBoxRef} className={styles.orderBlockZone} data-role="demand" aria-hidden="true"><span>{demandOrderBlock?.source_timeframe.toUpperCase()} DEMAND OB</span></div>
        <div ref={supplyObBoxRef} className={styles.orderBlockZone} data-role="supply" aria-hidden="true"><span>{supplyOrderBlock?.source_timeframe.toUpperCase()} SUPPLY OB</span></div>
      </div>
      <details className={styles.dataDisclosure}>
        <summary>View latest candle values</summary>
        <div className={styles.tableScroll}>
          <table className={styles.candleTable}>
            <thead><tr><th>State</th><th>Date</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Volume</th></tr></thead>
            <tbody>
              {recent.map((candle) => (
                <tr key={candle.time}>
                  <td>{candle.state ?? "CONFIRMED"}</td>
                  <td>{new Date(candle.time).toLocaleString("en-IN")}</td>
                  <td>{candle.open.toLocaleString("en-IN")}</td>
                  <td>{candle.high.toLocaleString("en-IN")}</td>
                  <td>{candle.low.toLocaleString("en-IN")}</td>
                  <td>{candle.close.toLocaleString("en-IN")}</td>
                  <td>{candle.volume?.toLocaleString("en-IN") ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
