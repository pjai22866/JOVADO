"use client";

import { useEffect, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getIndexTrendPullback } from "@/lib/api";
import type { IndexTrendPullbackResponse, TrendPullbackLeg, TrendSupportRead } from "@/types/all-index";

function price(value: number | null) {
  return value === null ? "—" : `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function readable(value: string) {
  return value.replaceAll("_", " ").toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function tone(value: string) {
  if (value.includes("READY") || value.includes("ACTIVE")) return "var(--accent-up-text)";
  if (value.includes("WAIT") || value.includes("APPROACHING") || value.includes("HOLD")) return "var(--accent-warn-text)";
  return "var(--muted-text)";
}

function TrendFrame({ label, read }: { label: string; read: TrendSupportRead }) {
  return <div className="min-w-0 rounded-xl border px-3 py-2" style={{ borderColor: "var(--border-subtle)", background: "var(--surface-1)" }}>
    <p className="text-[11px] font-bold uppercase tracking-[0.12em]" style={{ color: "var(--muted-text)" }}>{label}</p>
    <p className="mt-1 text-sm font-semibold" style={{ color: tone(read.state) }}>{readable(read.state)}</p>
    <p className="mt-1 text-xs" style={{ color: "var(--muted-text)" }}>RSI {read.rsi ?? "—"} · EMA20/50 {read.ema20 ?? "—"}/{read.ema50 ?? "—"}</p>
  </div>;
}

function PullbackLegCard({ leg }: { leg: TrendPullbackLeg }) {
  return <article className="rounded-xl border p-3" style={{ borderColor: "var(--border-subtle)", background: "var(--surface-1)" }}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-sm font-bold" style={{ color: "var(--text-primary)" }}>{leg.label}</h4>
      <span className="text-xs font-bold" style={{ color: tone(leg.state) }}>{readable(leg.state)}</span>
    </div>
    <p className="mt-2 text-sm leading-6" style={{ color: "var(--muted-text)" }}>{leg.reason}</p>
    {(leg.entry !== null || leg.invalidation !== null) && <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>Entry above <strong>{price(leg.entry)}</strong> · Invalid below <strong>{price(leg.invalidation)}</strong></p>}
  </article>;
}

export function TrendPullbackPlan({ indexName, symbol }: { indexName: string; symbol: string }) {
  const [data, setData] = useState<IndexTrendPullbackResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const loading = data === null && error === null;

  useEffect(() => {
    const controller = new AbortController();
    getIndexTrendPullback(indexName, symbol, controller.signal)
      .then(setData)
      .catch((cause) => {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(cause instanceof ApiError ? cause.message : "Couldn't load the Trend Pullback plan.");
      });
    return () => controller.abort();
  }, [indexName, symbol]);

  return <GlassCard>
    <p className="text-xs font-bold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Trend Pullback</p>
    <h3 className="mt-1 text-lg font-bold" style={{ color: "var(--text-primary)" }}>{symbol}: parent 60-support → child 40 reclaim</h3>
    <p className="mt-1 text-sm" style={{ color: "var(--muted-text)" }}>A 35–38 sweep is valid only after it reclaims RSI 40. This is context, not an automatic trade call.</p>
    <div className="mt-4" aria-live="polite">
      {loading && <p className="text-sm" style={{ color: "var(--muted-text)" }}>Reading the timeframe ladder…</p>}
      {error && <p className="rounded-xl border p-3 text-sm" style={{ borderColor: "var(--down-text)", color: "var(--down-text)" }}>{error}</p>}
      {data && <>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <TrendFrame label="Monthly" read={data.trend.monthly} />
          <TrendFrame label="Weekly" read={data.trend.weekly} />
          <TrendFrame label="Daily" read={data.trend.daily} />
          <TrendFrame label="1 Hour" read={data.trend.hourly} />
        </div>
        <div className="mt-3 space-y-2">{data.legs.map((leg) => <PullbackLegCard key={leg.label} leg={leg} />)}</div>
      </>}
    </div>
  </GlassCard>;
}
