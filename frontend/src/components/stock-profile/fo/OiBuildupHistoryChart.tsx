"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { ApiError, getFoOiBuildupHistory } from "@/lib/api";
import type { FoBuildupSignal, FoOiBuildupHistory, FoOiBuildupPoint } from "@/types/stock-profile";

// Same grid + click/hover + detail-panel pattern as AccumulationDistributionCalendar.tsx
// / SeasonalityHeatmap.tsx — a fixed-width flex row would leave empty
// space when the day count doesn't divide evenly, so this uses a grid
// sized to the actual count, same fix applied to those two.

const SIGNAL_LABEL: Record<FoBuildupSignal, string> = {
  LONG_BUILDUP: "Long Buildup",
  SHORT_BUILDUP: "Short Buildup",
  SHORT_COVERING: "Short Covering",
  LONG_UNWINDING: "Long Unwinding",
  NEUTRAL: "Neutral",
  MIXED: "Mixed",
  NO_MATERIAL_CHANGE: "No material change",
};

const SIGNAL_TONE: Record<FoBuildupSignal, BadgeTone> = {
  LONG_BUILDUP: "up",
  SHORT_BUILDUP: "down",
  SHORT_COVERING: "dim",
  LONG_UNWINDING: "dim",
  NEUTRAL: "neutral",
  MIXED: "neutral",
  NO_MATERIAL_CHANGE: "neutral",
};

const SIGNAL_COLOR: Record<FoBuildupSignal, string> = {
  LONG_BUILDUP: "var(--accent-up)",
  SHORT_BUILDUP: "var(--down)",
  SHORT_COVERING: "var(--accent-peak)",
  LONG_UNWINDING: "var(--text-secondary)",
  NEUTRAL: "var(--text-secondary)",
  MIXED: "var(--text-secondary)",
  NO_MATERIAL_CHANGE: "var(--text-secondary)",
};

function dayOfMonth(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr.slice(-2) : String(d.getDate());
}

function BuildupStrip({ series }: { series: FoOiBuildupPoint[] }) {
  const [selected, setSelected] = useState<string | null>(null);
  const active = series.find((d) => d.date === selected) ?? series[series.length - 1];

  const counts = series.reduce<Record<string, number>>((acc, d) => {
    acc[d.signal] = (acc[d.signal] ?? 0) + 1;
    return acc;
  }, {});
  const last7 = series.slice(-7);
  const last7Counts = last7.reduce<Record<string, number>>((acc, d) => {
    acc[d.signal] = (acc[d.signal] ?? 0) + 1;
    return acc;
  }, {});
  const dominant7 = Object.entries(last7Counts).sort((a, b) => b[1] - a[1])[0]?.[0] as FoBuildupSignal | undefined;

  return (
    <div>
      <div className="grid gap-1.5" style={{ gridTemplateColumns: `repeat(${series.length}, minmax(0, 1fr))` }}>
        {series.map((d) => {
          const isActive = active.date === d.date;
          return (
            <button
              key={d.date}
              type="button"
              onClick={() => setSelected(d.date)}
              onMouseEnter={() => setSelected(d.date)}
              className="flex aspect-square w-full flex-col items-center justify-center rounded text-[10px] font-medium"
              style={{
                backgroundColor: `color-mix(in srgb, ${SIGNAL_COLOR[d.signal]} 55%, var(--surface))`,
                color: "var(--text-primary)",
                outline: isActive ? "2px solid var(--accent-peak)" : "1px solid transparent",
                outlineOffset: 1,
              }}
              title={`${d.date}: ${SIGNAL_LABEL[d.signal]}`}
            >
              {dayOfMonth(d.date)}
            </button>
          );
        })}
      </div>

      <div className="mt-4 rounded-lg p-3" style={{ backgroundColor: "var(--accent-dim)" }}>
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
            {active.date}
          </span>
          <Badge tone={SIGNAL_TONE[active.signal]}>{SIGNAL_LABEL[active.signal]}</Badge>
        </div>
        <div className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Price Δ</div>
            <div className="font-medium tabular-nums" style={{ color: active.price_chg_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
              {active.price_chg_pct >= 0 ? "+" : ""}
              {active.price_chg_pct.toFixed(2)}%
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>OI Δ</div>
            <div className="font-medium tabular-nums" style={{ color: active.oi_chg_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
              {active.oi_chg_pct >= 0 ? "+" : ""}
              {active.oi_chg_pct.toFixed(2)}%
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>OI</div>
            <div className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
              {active.oi.toLocaleString("en-IN")}
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Close</div>
            <div className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
              ₹{active.close.toFixed(2)}
            </div>
          </div>
        </div>
      </div>

      {dominant7 && (
        <div className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>
          📌 Last 7 days dominated by:{" "}
          <span style={{ color: SIGNAL_COLOR[dominant7], fontWeight: 600 }}>{SIGNAL_LABEL[dominant7]}</span>
          {" · "}
          {Object.entries(counts)
            .map(([sig, n]) => `${SIGNAL_LABEL[sig as FoBuildupSignal]}: ${n}`)
            .join(" · ")}
        </div>
      )}
    </div>
  );
}

export function OiBuildupHistoryChart({ symbol }: { symbol: string }) {
  const [data, setData] = useState<FoOiBuildupHistory | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getFoOiBuildupHistory(symbol, 30)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load OI buildup history.");
        setData(null);
      });
  }, [symbol]);

  if (error) {
    return (
      <p className="text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }
  if (!data) {
    return <div className="animate-pulse rounded-xl" style={{ height: 140, backgroundColor: "var(--surface)" }} />;
  }
  if (!data.available || data.series.length < 5) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough F&amp;O history for a buildup signal timeline yet.
      </p>
    );
  }

  return <BuildupStrip series={data.series} />;
}
