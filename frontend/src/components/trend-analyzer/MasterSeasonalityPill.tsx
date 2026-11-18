"use client";

import { useEffect, useState } from "react";
import { ApiError, getSeasonalityDetail } from "@/lib/api";
import type { SeasonalityDetail } from "@/types/stock-profile";

function tone(value: number | null): string {
  if (value === null) return "var(--text-primary)";
  return value > 0 ? "var(--accent-up-text)" : value < 0 ? "var(--down-text)" : "var(--text-primary)";
}

/**
 * The decision ribbon deliberately reads the same master detail response as
 * the Stock Profile and the main Seasonality workspace.  It must never use
 * Research V2's separate candle-derived seasonality report for display.
 */
export function MasterSeasonalityPill({ symbol }: { symbol: string }) {
  const [result, setResult] = useState<{ symbol: string; detail: SeasonalityDetail | null; error: string | null }>({ symbol: "", detail: null, error: null });

  useEffect(() => {
    let active = true;
    getSeasonalityDetail(symbol)
      .then((value) => {
        if (active) setResult({ symbol, detail: value, error: null });
      })
      .catch((cause) => {
        if (active) setResult({ symbol, detail: null, error: cause instanceof ApiError ? cause.message : "Master data unavailable." });
      });
    return () => { active = false; };
  }, [symbol]);

  const currentMonth = new Date().getMonth() + 1;
  const detail = result.symbol === symbol ? result.detail : null;
  const error = result.symbol === symbol ? result.error : null;
  const month = detail?.months.find((item) => item.month === currentMonth) ?? null;
  const value = month ? `${month.avg_return >= 0 ? "+" : ""}${month.avg_return.toFixed(2)}% avg` : error ? "Unavailable" : "Loading…";
  const description = month
    ? `${month.month_name} · ${month.years} completed samples · ${month.win_rate.toFixed(0)}% positive${detail?.history_through ? ` · history through ${detail.history_through}` : ""}`
    : error ?? "Reading TradON master Seasonality data.";

  return (
    <details className="min-w-[132px] flex-1 rounded-lg border px-2.5 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
      <summary className="cursor-pointer list-none">
        <span className="block text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>Seasonality</span>
        <span className="mt-0.5 block truncate text-xs font-semibold" style={{ color: tone(month?.avg_return ?? null) }}>{value}</span>
      </summary>
      <p className="mt-2 text-[10px] leading-4" style={{ color: "var(--text-secondary)" }}>{description}</p>
    </details>
  );
}
