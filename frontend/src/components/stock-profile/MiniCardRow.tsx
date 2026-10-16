"use client";

import { useEffect, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { Badge } from "@/components/ui/Badge";
import { ApiError, getSeasonalityDetail } from "@/lib/api";
import type { DeliveryInfo, OiSummary, SeasonalityDetail, SeasonalityMonth } from "@/types/stock-profile";
import { ContextVerdictContent } from "./ContextVerdictCard";

const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

function CardTitle({ children }: { children: React.ReactNode }) {
  return (
    <h4 className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
      {children}
    </h4>
  );
}

function DeliveryCard({ delivery }: { delivery: DeliveryInfo }) {
  const isReady = !delivery.status || delivery.status === "READY";
  return (
    <GlassCard>
      <div className="flex items-center justify-between gap-2">
        <CardTitle>Delivery</CardTitle>
        {!delivery.verdict && !isReady && <Badge tone={delivery.status === "STALE" ? "warning" : "dim"}>{delivery.status}</Badge>}
      </div>
      {delivery.verdict && (
        <div className="mt-3">
          <ContextVerdictContent verdict={delivery.verdict} compact />
        </div>
      )}
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <div>
          <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
            Latest
          </div>
          <div className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {delivery.today_pct !== null ? `${delivery.today_pct.toFixed(1)}%` : "—"}
          </div>
        </div>
        <div>
          <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
            5d avg
          </div>
          <div className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {delivery.avg_5d !== null ? `${delivery.avg_5d.toFixed(1)}%` : "—"}
          </div>
        </div>
        <div>
          <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
            20d avg
          </div>
          <div className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {delivery.avg_20d !== null ? `${delivery.avg_20d.toFixed(1)}%` : "—"}
          </div>
        </div>
      </div>
      {delivery.shock && (
        <div className="mt-3">
          <Badge tone="up">Delivery shock</Badge>
        </div>
      )}
      {!isReady && delivery.reason && (
        <div className="mt-2 text-[10px] leading-4" style={{ color: "var(--text-secondary)" }}>
          {delivery.reason}
        </div>
      )}
      {delivery.data_through && (
        <div className="mt-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
          data through {delivery.data_through}
        </div>
      )}
      {delivery.sparkline.length > 1 && <Sparkline points={delivery.sparkline.map((p) => p.deliv_pct)} />}
    </GlassCard>
  );
}

function SeasonalityCard({ symbol }: { symbol: string }) {
  const [result, setResult] = useState<{ symbol: string; detail: SeasonalityDetail | null; error: string | null }>({ symbol: "", detail: null, error: null });

  useEffect(() => {
    let active = true;
    getSeasonalityDetail(symbol)
      .then((detail) => {
        if (!active) return;
        setResult({ symbol, detail, error: null });
      })
      .catch((cause) => {
        if (!active) return;
        setResult({ symbol, detail: null, error: cause instanceof ApiError ? cause.message : "Seasonality data could not be loaded." });
      });
    return () => { active = false; };
  }, [symbol]);

  const currentMonth = new Date().getMonth() + 1;
  const detail = result.symbol === symbol ? result.detail : null;
  const error = result.symbol === symbol ? result.error : null;
  const months = detail?.months ?? [];
  const data = months.find((m) => m.month === currentMonth);

  // Sorted by calendar month (Jan..Dec), not by return, so the sparkline
  // reads as a year-shaped seasonal pattern rather than a ranked chart.
  const byMonth = [...months].sort((a, b) => a.month - b.month);
  let best: SeasonalityMonth | null = null;
  let worst: SeasonalityMonth | null = null;
  for (const m of months) {
    if (m.status && m.status !== "READY") continue;
    if (!best || m.avg_return > best.avg_return) best = m;
    if (!worst || m.avg_return < worst.avg_return) worst = m;
  }

  return (
    <GlassCard>
      <div className="flex items-center justify-between gap-2">
        <CardTitle>Seasonality · {MONTH_NAMES[currentMonth - 1]}</CardTitle>
        {data?.sample_tier && (
          <Badge tone={data.sample_tier === "ESTABLISHED" ? "up" : data.sample_tier === "PROVISIONAL" ? "warning" : "dim"}>
            {data.sample_tier}
          </Badge>
        )}
      </div>
      {!detail && !error ? (
        <div className="mt-3 h-16 animate-pulse rounded-lg" style={{ backgroundColor: "var(--surface-raised)" }} />
      ) : error ? (
        <div className="mt-3 text-xs leading-5" style={{ color: "var(--down-text)" }}>
          {error}
        </div>
      ) : data ? (
        <>
          <div className="mt-3 flex items-baseline gap-2">
            <span
              className="font-[family-name:var(--font-heading)] text-xl font-bold"
              style={{ color: data.avg_return >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}
            >
              {data.avg_return >= 0 ? "+" : ""}
              {data.avg_return.toFixed(1)}%
            </span>
            <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
              avg return
            </span>
          </div>
          <div className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            {data.win_rate.toFixed(0)}% positive · {data.years} completed samples
          </div>
        </>
      ) : (
        <div className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
          — not enough history
        </div>
      )}
      {detail && byMonth.length > 1 && <Sparkline points={byMonth.map((m) => m.avg_return)} />}
      {detail && best && worst && (
        <div className="mt-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
          Best: {MONTH_NAMES[best.month - 1]} (+{best.avg_return.toFixed(1)}%) · Worst: {MONTH_NAMES[worst.month - 1]} (
          {worst.avg_return.toFixed(1)}%)
        </div>
      )}
      {detail?.history_through && (
        <div className="mt-2 text-[10px]" style={{ color: "var(--text-secondary)" }}>
          history through {detail.history_through}
        </div>
      )}
    </GlassCard>
  );
}

function Sparkline({ points }: { points: number[] }) {
  if (points.length < 2) return null;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const range = max - min || 1;
  const w = 100;
  const h = 28;
  const step = w / (points.length - 1);
  const coords = points.map((v, i) => `${(i * step).toFixed(1)},${(h - ((v - min) / range) * h).toFixed(1)}`);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="mt-2 h-7 w-full" preserveAspectRatio="none">
      <polyline points={coords.join(" ")} fill="none" stroke="var(--accent-up)" strokeWidth="1.5" />
    </svg>
  );
}

function FoOiCard({ oi }: { oi: OiSummary }) {
  if (!oi.available) {
    const notEligible = oi.eligibility === "NOT_ELIGIBLE";
    return (
      <GlassCard>
        <div className="flex items-center justify-between gap-2">
          <CardTitle>F&amp;O · OI</CardTitle>
          {!oi.verdict && (
            <Badge tone={oi.status === "STALE" ? "warning" : "dim"}>
              {notEligible ? "NOT F&O" : oi.status ?? "UNAVAILABLE"}
            </Badge>
          )}
        </div>
        {oi.verdict && (
          <div className="mt-3">
            <ContextVerdictContent verdict={oi.verdict} compact />
          </div>
        )}
        {!oi.verdict && (
          <>
            <div className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
              {notEligible ? "Not in the current NSE F&O universe" : "No current F&O context"}
            </div>
            <div className="mt-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
              {oi.reason ?? "F&O-eligible symbols only"}
            </div>
          </>
        )}
        {oi.as_of && (
          <div className="mt-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
            data through {oi.as_of}
          </div>
        )}
      </GlassCard>
    );
  }

  const change5d = oi.change_5d_pct ?? null;

  return (
    <GlassCard>
      <CardTitle>F&amp;O · OI</CardTitle>
      {oi.verdict && (
        <div className="mt-3">
          <ContextVerdictContent verdict={oi.verdict} compact />
        </div>
      )}
      <div className="mt-3 flex items-baseline gap-2">
        <span className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
          {oi.latest_oi?.toLocaleString("en-IN")}
        </span>
        {change5d !== null && (
          <span className="text-xs font-medium" style={{ color: change5d >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
            {change5d >= 0 ? "+" : ""}
            {change5d.toFixed(1)}% 5d
          </span>
        )}
      </div>
      {oi.change_20d_pct !== null && oi.change_20d_pct !== undefined && (
        <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
          {oi.change_20d_pct >= 0 ? "+" : ""}
          {oi.change_20d_pct.toFixed(1)}% 20d
        </div>
      )}
      {oi.sparkline && <Sparkline points={oi.sparkline.map((p) => p.oi)} />}
      <div className="mt-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
        as of {oi.as_of}
      </div>
    </GlassCard>
  );
}

function CorpActionCard() {
  return (
    <GlassCard>
      <CardTitle>Corp Action</CardTitle>
      <div className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
        — soon
      </div>
    </GlassCard>
  );
}

export function MiniCardRow({
  symbol,
  delivery,
  oiSummary,
}: {
  symbol: string;
  delivery: DeliveryInfo;
  oiSummary: OiSummary;
}) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <DeliveryCard delivery={delivery} />
      <SeasonalityCard symbol={symbol} />
      <FoOiCard oi={oiSummary} />
      <CorpActionCard />
    </div>
  );
}
