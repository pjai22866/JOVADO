"use client";

import { useEffect, useRef, useState } from "react";
import { createChart, HistogramSeries, LineSeries, type IChartApi, type ISeriesApi } from "lightweight-charts";
import { ApiError, getFoOiPriceHistory } from "@/lib/api";
import type { FoOiPriceHistory } from "@/types/stock-profile";

// Same readThemeColors + live re-theme pattern as PriceChart.tsx/
// ComparisonPane.tsx — canvas-based charts can't consume var(--x) CSS
// variables directly, so colors are resolved to their live computed
// value and re-applied on theme toggle via a MutationObserver.
function readThemeColors() {
  const style = getComputedStyle(document.documentElement);
  const v = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    text: v("--text-secondary", "#5B8B82"),
    border: v("--border", "#14342E"),
    up: v("--accent-up", "#34E6B8"),
    accent: v("--accent", "#0F766E"),
  };
}

export function OiPriceHistoryChart({ symbol }: { symbol: string }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const priceRef = useRef<ISeriesApi<"Line"> | null>(null);
  const oiRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const [data, setData] = useState<FoOiPriceHistory | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getFoOiPriceHistory(symbol, 60)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load OI vs Price history.");
        setData(null);
      });
  }, [symbol]);

  useEffect(() => {
    if (!containerRef.current || !data || !data.available || data.series.length < 2) return;
    const colors = readThemeColors();
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "transparent" }, textColor: colors.text, panes: { separatorColor: colors.border } },
      grid: { vertLines: { color: colors.border }, horzLines: { color: colors.border } },
      rightPriceScale: { borderColor: colors.border },
      timeScale: { borderColor: colors.border },
      autoSize: true,
      // Fixed-window historical view, not live data needing navigation —
      // disable pan/zoom so the full 60-day range is always visible at
      // once, no dragging.
      handleScroll: false,
      handleScale: false,
    });
    chartRef.current = chart;

    const priceSeries = chart.addSeries(LineSeries, { color: colors.accent, lineWidth: 2, priceLineVisible: false }, 0);
    priceSeries.setData(
      data.series
        .filter((d) => d.close !== null)
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        .map((d) => ({ time: d.date, value: d.close as number })) as any
    );
    priceRef.current = priceSeries;

    const oiSeries = chart.addSeries(HistogramSeries, { color: colors.up, priceLineVisible: false }, 1);
    oiSeries.setData(
      data.series
        .filter((d) => d.total_oi !== null)
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        .map((d) => ({ time: d.date, value: d.total_oi as number })) as any
    );
    oiRef.current = oiSeries;
    chart.panes()[1]?.setHeight(80);
    chart.timeScale().fitContent();

    return () => {
      chart.remove();
      chartRef.current = null;
      priceRef.current = null;
      oiRef.current = null;
    };
  }, [data]);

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
      priceRef.current?.applyOptions({ color: colors.accent });
      oiRef.current?.applyOptions({ color: colors.up });
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  if (error) {
    return (
      <p className="text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }
  if (!data) {
    return <div className="w-full animate-pulse rounded-xl" style={{ height: 320, backgroundColor: "var(--surface)" }} />;
  }
  if (!data.available || data.series.length < 2) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough F&amp;O history for an OI-vs-price chart yet.
      </p>
    );
  }

  return <div ref={containerRef} className="w-full" style={{ height: 320 }} />;
}
