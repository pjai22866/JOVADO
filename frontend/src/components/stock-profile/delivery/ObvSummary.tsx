"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { ApiError, getObvSummary } from "@/lib/api";
import type { ObvSummaryResponse, ObvTimeframe } from "@/types/stock-profile";

const DIVERGENCE_TONE: Record<ObvSummaryResponse["divergence"], BadgeTone> = {
  BULLISH: "up",
  BEARISH: "down",
  NONE: "dim",
};

const DIVERGENCE_LABEL: Record<ObvSummaryResponse["divergence"], string> = {
  BULLISH: "Bullish divergence",
  BEARISH: "Bearish divergence",
  NONE: "No divergence",
};

// Grounded in the same divergence signal already shown by the badge —
// no new claim, just a plain-language expansion of it.
const TAKEAWAY_EXPANSION: Record<ObvSummaryResponse["divergence"], string> = {
  NONE: "OBV is broadly tracking price, with no notable divergence over this window.",
  BULLISH: "This suggests buying pressure may be building even though price hasn't confirmed it yet.",
  BEARISH: "This suggests selling pressure may be building even though price hasn't confirmed it yet.",
};

const TIMEFRAMES: { value: ObvTimeframe; label: string }[] = [
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
];

// Mirrors the backend's _format_market_cap bucket thresholds (fundamentals.py)
// — no ₹ prefix since OBV is a share count, not currency.
function formatObv(value: number): string {
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 1e12) return `${sign}${(abs / 1e12).toFixed(2)} Lakh Cr`;
  if (abs >= 1e10) return `${sign}${(abs / 1e10).toFixed(2)} K Cr`;
  if (abs >= 1e7) return `${sign}${(abs / 1e7).toFixed(2)} Cr`;
  if (abs >= 1e5) return `${sign}${(abs / 1e5).toFixed(2)} L`;
  return `${sign}${abs.toLocaleString("en-IN")}`;
}

export function ObvSummary({ symbol }: { symbol: string }) {
  const [timeframe, setTimeframe] = useState<ObvTimeframe>("daily");
  const [data, setData] = useState<ObvSummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = `${symbol}:${timeframe}`;
    requestKeyRef.current = key;
    getObvSummary(symbol, timeframe)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load OBV.");
        setData(null);
      });
  }, [symbol, timeframe]);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          {data?.current_obv !== null && data?.current_obv !== undefined ? (
            <span className="text-lg font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>
              {formatObv(data.current_obv)}
            </span>
          ) : (
            <span className="text-lg font-semibold" style={{ color: "var(--text-secondary)" }}>
              —
            </span>
          )}
          {data?.pct_change !== null && data?.pct_change !== undefined && (
            <div className="mt-1 flex items-center gap-1 text-xs font-medium tabular-nums">
              <span style={{ color: data.pct_change >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
                {data.pct_change >= 0 ? "▲" : "▼"} {data.pct_change >= 0 ? "+" : ""}
                {data.pct_change}%
              </span>
              <span style={{ color: "var(--text-secondary)" }}>vs {data.lookback_label} ago</span>
            </div>
          )}
        </div>

        <div className="flex shrink-0 gap-1 text-xs">
          {TIMEFRAMES.map((tf) => (
            <button
              key={tf.value}
              type="button"
              onClick={() => setTimeframe(tf.value)}
              className="rounded-full px-3 py-1"
              style={{
                backgroundColor: timeframe === tf.value ? "var(--accent-dim)" : "transparent",
                color: timeframe === tf.value ? "var(--accent-up-text)" : "var(--text-secondary)",
              }}
            >
              {tf.label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          {error}
        </p>
      )}

      {!error && !data && (
        <div className="animate-pulse rounded-xl" style={{ height: 44, backgroundColor: "var(--surface)" }} />
      )}

      {data && (
        <div className="flex flex-col gap-2">
          <div>
            <Badge tone={DIVERGENCE_TONE[data.divergence]}>{DIVERGENCE_LABEL[data.divergence]}</Badge>
          </div>
          <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
            {data.description || "No divergence detected"} {TAKEAWAY_EXPANSION[data.divergence]}
          </p>
        </div>
      )}
    </div>
  );
}
