"use client";

import { useEffect, useRef, useState } from "react";
import { createChart, LineSeries, type IChartApi, type ISeriesApi } from "lightweight-charts";
import { ApiError, getFoPcrHistory } from "@/lib/api";
import type { FoPcrHistory } from "@/types/stock-profile";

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

export function PcrHistoryChart({ symbol }: { symbol: string }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const [data, setData] = useState<FoPcrHistory | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getFoPcrHistory(symbol, 30)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load PCR history.");
        setData(null);
      });
  }, [symbol]);

  useEffect(() => {
    if (!containerRef.current || !data || !data.available || data.series.length < 2) return;
    const colors = readThemeColors();
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "transparent" }, textColor: colors.text },
      grid: { vertLines: { color: colors.border }, horzLines: { color: colors.border } },
      rightPriceScale: { borderColor: colors.border },
      timeScale: { borderColor: colors.border },
      autoSize: true,
      // Fixed-window historical view, not live data needing navigation —
      // disable pan/zoom so the full 30-day range is always visible at
      // once, no dragging.
      handleScroll: false,
      handleScale: false,
    });
    chartRef.current = chart;

    const series = chart.addSeries(LineSeries, { color: colors.accentPeak, lineWidth: 2 });
    series.setData(
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      data.series.map((d) => ({ time: d.date, value: d.pcr })) as any
    );
    series.createPriceLine({ price: 1.3, color: colors.up, lineWidth: 1, lineStyle: 2, title: "Oversold 1.3" });
    series.createPriceLine({ price: 0.7, color: colors.down, lineWidth: 1, lineStyle: 2, title: "Overbought 0.7" });
    series.createPriceLine({ price: 1.0, color: colors.text, lineWidth: 1, lineStyle: 3, title: "" });
    seriesRef.current = series;
    chart.timeScale().fitContent();

    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, [data]);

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
      seriesRef.current?.applyOptions({ color: colors.accentPeak });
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
    return <div className="w-full animate-pulse rounded-xl" style={{ height: 260, backgroundColor: "var(--surface)" }} />;
  }
  if (!data.available || data.series.length < 2) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough F&amp;O history for a PCR chart yet.
      </p>
    );
  }

  return <div ref={containerRef} className="w-full" style={{ height: 260 }} />;
}
