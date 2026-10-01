"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getCandleSnapshots } from "@/lib/api";
import type { CandleSnapshotsResponse, ChartJumpTarget, SnapshotOutcome } from "@/types/stock-profile";
import { CandleSnapshotCard } from "./CandleSnapshotCard";
import { WindowSnapshotCard } from "./WindowSnapshotCard";

interface Rollup {
  total: number;
  breakoutCount: number;
  avgReturn20d: number | null;
  avgDrawdown: number | null;
}

function computeRollup(items: { outcome: SnapshotOutcome }[]): Rollup | null {
  if (items.length === 0) return null;
  const breakoutCount = items.filter((i) => i.outcome.breakout_10d).length;
  const returns20d = items.map((i) => i.outcome.return_20d).filter((v): v is number => v !== null);
  const drawdowns = items.map((i) => i.outcome.max_drawdown_10d).filter((v): v is number => v !== null);
  return {
    total: items.length,
    breakoutCount,
    avgReturn20d: returns20d.length ? returns20d.reduce((a, b) => a + b, 0) / returns20d.length : null,
    avgDrawdown: drawdowns.length ? drawdowns.reduce((a, b) => a + b, 0) / drawdowns.length : null,
  };
}

function RollupCard({ title, rollup }: { title: string; rollup: Rollup | null }) {
  if (!rollup) return null;
  return (
    <div className="rounded-xl p-3" style={{ backgroundColor: "var(--accent-dim)" }}>
      <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {title}
      </div>
      <p className="mt-1 text-sm" style={{ color: "var(--text-primary)" }}>
        <span className="font-semibold tabular-nums" style={{ color: "var(--accent-up-text)" }}>
          {rollup.breakoutCount} of {rollup.total}
        </span>{" "}
        similar setups led to a confirmed breakout
        {rollup.avgReturn20d !== null && (
          <>
            {" · avg forward return "}
            <span
              className="font-medium tabular-nums"
              style={{ color: rollup.avgReturn20d >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}
            >
              {rollup.avgReturn20d >= 0 ? "+" : ""}
              {rollup.avgReturn20d.toFixed(1)}%
            </span>{" "}
            (20d)
          </>
        )}
        {rollup.avgDrawdown !== null && (
          <>
            {" · avg max drawdown "}
            <span className="font-medium tabular-nums" style={{ color: "var(--down-text)" }}>
              {rollup.avgDrawdown.toFixed(1)}%
            </span>
          </>
        )}
      </p>
    </div>
  );
}

export function CandleSnapshotSection({
  symbol,
  onJumpToChart,
}: {
  symbol: string;
  onJumpToChart?: (target: ChartJumpTarget) => void;
}) {
  const [data, setData] = useState<CandleSnapshotsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getCandleSnapshots(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load candle snapshots.");
        setData(null);
      });
  }, [symbol]);

  const singleDayRollup = useMemo(() => (data ? computeRollup(data.single_day) : null), [data]);
  const windowRollup = useMemo(() => (data ? computeRollup(data.multi_day_window) : null), [data]);

  return (
    <GlassCard>
      <h3 className="mb-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        Delivery Spike — Candle Snapshots
      </h3>
      <p className="mb-4 text-xs" style={{ color: "var(--text-secondary)" }}>
        Unusual single-day and multi-day delivery activity in the last 60 sessions, matched on candle shape, level proximity,
        delivery percentile and volume participation. Historical outcomes are context, not forecasts.
      </p>

      {error && (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          {error}
        </p>
      )}

      {!error && !data && <div className="animate-pulse rounded-xl" style={{ height: 140, backgroundColor: "var(--surface)" }} />}

      {data && data.single_day.length === 0 && data.multi_day_window.length === 0 && (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          No unusual delivery spikes or multi-day delivery runs in the last 60 days.
        </p>
      )}

      {(singleDayRollup || windowRollup) && (
        <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <RollupCard title="Single-day spikes" rollup={singleDayRollup} />
          <RollupCard title="Multi-day runs" rollup={windowRollup} />
        </div>
      )}

      {data && data.single_day.length > 0 && (
        <div className="mb-4">
          <div className="mb-2 text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Single-day spikes
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {data.single_day.map((s) => (
              <CandleSnapshotCard key={s.target.date} snapshot={s} onJumpToChart={onJumpToChart} />
            ))}
          </div>
        </div>
      )}

      {data && data.multi_day_window.length > 0 && (
        <div>
          <div className="mb-2 text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Multi-day delivery runs
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {data.multi_day_window.map((w) => (
              <WindowSnapshotCard key={w.target.bars[0]?.date} snapshot={w} onJumpToChart={onJumpToChart} />
            ))}
          </div>
        </div>
      )}
    </GlassCard>
  );
}
