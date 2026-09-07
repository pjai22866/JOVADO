"use client";

import { useEffect, useRef, useState } from "react";
import {
  createChart,
  createSeriesMarkers,
  CandlestickSeries,
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import type { ChartBar, ChartJumpRange } from "@/types/stock-profile";

// Same padding used by the old single-pane jump — kept identical so a
// comparison pane and a plain jump read as the same amount of context.
const PADDING_BARS = 15;

function readThemeColors() {
  const style = getComputedStyle(document.documentElement);
  const v = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    text: v("--text-secondary", "#5B8B82"),
    border: v("--border", "#14342E"),
    up: v("--accent-up", "#34E6B8"),
    down: v("--down", "#F87171"),
    accentPeak: v("--accent-peak", "#5CFFDA"),
  };
}

// One independently-zoomed mini chart — its own timeScale, its own local
// window. Two of these (target + match) are used side by side rather
// than one shared chart, since the two date ranges can be years apart:
// a single shared timeline would either show the whole span (candles
// shrink to sub-pixel width, unreadable) or favor one side over the
// other. Independent panes stay readable regardless of the real
// calendar distance between them.
export function ComparisonPane({
  label,
  bars,
  range,
  markerLabel,
}: {
  label: string;
  bars: ChartBar[];
  range: ChartJumpRange;
  markerLabel: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candlesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const [hoverLogical, setHoverLogical] = useState<number | null>(null);

  // Derived at render time (not effect-driven state) — bars/range are
  // already available as props, so this needs no useEffect+setState
  // round-trip, and it's what the JSX below reads directly.
  const fromIdx = bars.findIndex((b) => b.date === range.from);
  const toIdx = bars.findIndex((b) => b.date === range.to);
  const notFound = fromIdx === -1 || toIdx === -1;

  useEffect(() => {
    if (!containerRef.current || bars.length === 0 || notFound) return;

    const colors = readThemeColors();
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "transparent" }, textColor: colors.text, panes: { separatorColor: colors.border } },
      grid: { vertLines: { color: colors.border }, horzLines: { color: colors.border } },
      rightPriceScale: { borderColor: colors.border, scaleMargins: { top: 0.1, bottom: 0.15 } },
      timeScale: { borderColor: colors.border },
      autoSize: true,
    });
    chartRef.current = chart;

    const candles = chart.addSeries(
      CandlestickSeries,
      { upColor: colors.up, downColor: colors.down, borderVisible: false, wickUpColor: colors.up, wickDownColor: colors.down },
      0
    );
    candles.setData(
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      bars.map((b) => ({ time: b.date, open: b.open, high: b.high, low: b.low, close: b.close })) as any
    );
    candlesRef.current = candles;

    const hasVolume = bars.some((b) => b.volume !== null);
    if (hasVolume) {
      const volumeSeries = chart.addSeries(HistogramSeries, { color: colors.up, priceLineVisible: false }, 1);
      volumeSeries.setData(
        bars
          .filter((b) => b.volume !== null)
          .map((b) => ({
            time: b.date,
            value: b.volume as number,
            color: b.close >= b.open ? colors.up : colors.down,
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
          })) as any
      );
      chart.panes()[1]?.setHeight(60);
      chart.priceScale("right", 1).applyOptions({ scaleMargins: { top: 0.1, bottom: 0 } });
      volumeRef.current = volumeSeries;
    }

    const isSingleDay = range.from === range.to;
    const markers: SeriesMarker<Time>[] = isSingleDay
      ? [{ time: range.from as Time, position: "aboveBar", color: colors.accentPeak, shape: "circle", text: markerLabel }]
      : [
          { time: range.from as Time, position: "aboveBar", color: colors.accentPeak, shape: "arrowDown", text: `${markerLabel} start` },
          { time: range.to as Time, position: "aboveBar", color: colors.accentPeak, shape: "arrowDown", text: `${markerLabel} end` },
        ];
    createSeriesMarkers(candles, markers);

    chart.timeScale().setVisibleLogicalRange({ from: fromIdx - PADDING_BARS, to: toIdx + PADDING_BARS });

    const handleCrosshairMove = (param: MouseEventParams) => {
      setHoverLogical(typeof param.logical === "number" ? param.logical : null);
    };
    chart.subscribeCrosshairMove(handleCrosshairMove);

    return () => {
      chart.unsubscribeCrosshairMove(handleCrosshairMove);
      chart.remove();
      chartRef.current = null;
      candlesRef.current = null;
      volumeRef.current = null;
    };
  }, [bars, range, markerLabel, fromIdx, toIdx, notFound]);

  // Re-theme in place when the user toggles light/dark, same approach as
  // PriceChart.tsx: layout/grid via applyOptions, plus (unlike PriceChart,
  // which skips this for its more complex multi-overlay chart) the candle
  // and volume colors too, since this pane's only series are candles +
  // one histogram — cheap to recolor directly rather than leaving them
  // stuck on the theme active at creation time.
  useEffect(() => {
    const observer = new MutationObserver(() => {
      if (!chartRef.current) return;
      const colors = readThemeColors();
      chartRef.current.applyOptions({
        layout: { textColor: colors.text, panes: { separatorColor: colors.border } },
        grid: { vertLines: { color: colors.border }, horzLines: { color: colors.border } },
        rightPriceScale: { borderColor: colors.border },
        timeScale: { borderColor: colors.border },
      });
      candlesRef.current?.applyOptions({
        upColor: colors.up,
        downColor: colors.down,
        wickUpColor: colors.up,
        wickDownColor: colors.down,
      });
      volumeRef.current?.setData(
        bars
          .filter((b) => b.volume !== null)
          .map((b) => ({
            time: b.date,
            value: b.volume as number,
            color: b.close >= b.open ? colors.up : colors.down,
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
          })) as any
      );
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, [bars]);

  const displayBar = hoverLogical !== null && hoverLogical >= 0 && hoverLogical < bars.length ? bars[hoverLogical] : (bars[toIdx] ?? null);

  return (
    <div className="flex flex-1 flex-col rounded-xl border p-3" style={{ borderColor: "var(--border)" }}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
          {label}
        </span>
        {displayBar && (
          <span className="flex flex-wrap gap-2 text-[10px] tabular-nums" style={{ color: "var(--text-secondary)" }}>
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
          </span>
        )}
      </div>
      {notFound ? (
        <div className="flex flex-1 items-center justify-center text-xs" style={{ color: "var(--text-secondary)" }}>
          No chart data for this date range.
        </div>
      ) : (
        <div ref={containerRef} style={{ height: 280 }} />
      )}
    </div>
  );
}
