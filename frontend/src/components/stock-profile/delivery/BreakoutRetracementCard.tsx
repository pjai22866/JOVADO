"use client";

import { useEffect, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { ApiError, getBreakoutRetracement } from "@/lib/api";
import type { BreakoutPhaseStats, BreakoutRetracementResponse, BreakoutTimeframe } from "@/types/stock-profile";

const PHASE_TONE: Record<BreakoutPhaseStats["label"], BadgeTone> = {
  Accumulation: "up",
  "Distribution/Weak": "down",
  Neutral: "neutral",
  "—": "dim",
  "Not applicable / Pending": "dim",
};

const VERDICT_TONE: Record<string, BadgeTone> = {
  "HIGH-CONVICTION SETUP": "up",
  "MODERATE SETUP": "neutral",
  "RETRACEMENT BUYING — NO PRE-ACCUM": "neutral",
  "WEAK — DISTRIBUTION ON RETRACEMENT": "down",
  INCONCLUSIVE: "dim",
};

function PhaseCard({ title, stats, windowLabel }: { title: string; stats: BreakoutPhaseStats; windowLabel?: string }) {
  return (
    <div className="rounded-lg p-3 text-center" style={{ backgroundColor: "var(--accent-dim)" }}>
      <div className="text-[9px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {title}
      </div>
      <div className="mt-1">
        <Badge tone={PHASE_TONE[stats.label]}>{stats.label}</Badge>
      </div>
      <div className="mt-1.5 text-[11px]" style={{ color: "var(--text-primary)" }}>
        Deliv: {stats.avg_deliv !== null ? `${stats.avg_deliv}%` : "—"} · DV: {stats.avg_dv !== null ? `${stats.avg_dv}L` : "—"}
      </div>
      {windowLabel && (
        <div className="text-[9px]" style={{ color: "var(--text-secondary)" }}>
          {windowLabel}
        </div>
      )}
    </div>
  );
}

export function BreakoutRetracementCard({ symbol }: { symbol: string }) {
  const [timeframe, setTimeframe] = useState<BreakoutTimeframe>("daily");
  const [data, setData] = useState<BreakoutRetracementResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = `${symbol}:${timeframe}`;
    requestKeyRef.current = key;
    getBreakoutRetracement(symbol, timeframe)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load breakout-retracement data.");
        setData(null);
      });
  }, [symbol, timeframe]);

  return (
    <GlassCard>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          Breakout-Retracement-Accumulation Detector
        </h3>
        <div className="flex gap-1 text-xs">
          {(["daily", "weekly"] as const).map((tf) => (
            <button
              key={tf}
              onClick={() => setTimeframe(tf)}
              className="rounded-full px-3 py-1 capitalize"
              style={{
                backgroundColor: timeframe === tf ? "var(--accent-dim)" : "transparent",
                color: timeframe === tf ? "var(--accent-up-text)" : "var(--text-secondary)",
              }}
            >
              {tf}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
          {error}
        </p>
      )}

      {!error && !data && (
        <div className="mt-3 animate-pulse rounded-xl" style={{ height: 200, backgroundColor: "var(--surface)" }} />
      )}

      {data && (
        <>
          <div className="mt-4 rounded-xl p-4" style={{ backgroundColor: "var(--accent-dim)" }}>
            <Badge tone={VERDICT_TONE[data.verdict.label] ?? "dim"}>{data.verdict.label}</Badge>
            <p className="mt-2 text-sm" style={{ color: "var(--text-primary)" }}>
              {data.verdict.detail}
            </p>
            <p className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>
              Breakout detected: {data.breakout.start_date} · Move: +{data.breakout.gain_pct}% · Peak: ₹{data.breakout.peak_price}
              · Current retracement: {data.retracement_pct}% of move
            </p>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-5">
            <PhaseCard title="Pre-10d" stats={data.phases.pre_10d} windowLabel="10d window" />
            <PhaseCard title="Pre-15d" stats={data.phases.pre_15d} windowLabel="15d window" />
            <PhaseCard title="Pre-20d" stats={data.phases.pre_20d} windowLabel="20d window" />
            <PhaseCard title="Breakout" stats={data.phases.breakout} />
            <PhaseCard title="Retracement" stats={data.phases.retracement} windowLabel="current" />
          </div>
        </>
      )}
    </GlassCard>
  );
}
