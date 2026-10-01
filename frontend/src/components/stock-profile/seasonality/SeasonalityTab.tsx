"use client";

import { useEffect, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { Badge } from "@/components/ui/Badge";
import { ApiError, getSeasonalityDetail } from "@/lib/api";
import type { SeasonalityDetail, SeasonalityMonth } from "@/types/stock-profile";
import { SeasonalitySummaryCard } from "./SeasonalitySummaryCard";
import { SeasonalityKpiRow } from "./SeasonalityKpiRow";
import { SeasonalVerdictBanner } from "./SeasonalVerdictBanner";
import { CurrentMonthProgress } from "./CurrentMonthProgress";
import { BestWorstMonths } from "./BestWorstMonths";
import { YearByYearPills } from "./YearByYearPills";
import { SeasonalityHeatmap } from "./SeasonalityHeatmap";
import { NiftyRelativeTable } from "./NiftyRelativeTable";
import { MonthDetailGrid } from "./MonthDetailGrid";

function SectionCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <GlassCard>
      <h3 className="mb-4 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        {title}
      </h3>
      {children}
    </GlassCard>
  );
}

export function SeasonalityTab({ symbol, canonicalMonths }: { symbol: string; canonicalMonths: SeasonalityMonth[] }) {
  const [data, setData] = useState<SeasonalityDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Same stale-request guard as DeliveryVolumeTab.tsx / PriceChart.tsx.
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getSeasonalityDetail(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load seasonality data.");
        setData(null);
      });
  }, [symbol]);

  if (error && canonicalMonths.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }

  if (error && canonicalMonths.length > 0) {
    return <CanonicalSeasonalityView months={canonicalMonths} />;
  }

  if (!data) {
    return (
      <div className="space-y-6">
        {[0, 1, 2].map((i) => (
          <div key={i} className="animate-pulse rounded-2xl" style={{ height: 160, backgroundColor: "var(--surface)" }} />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <SeasonalitySummaryCard summary={data.summary} />

      <SectionCard title="Seasonality overview">
        <SeasonalityKpiRow data={data.current_month} />
      </SectionCard>

      <SeasonalVerdictBanner verdict={data.verdict} />

      <SectionCard title={`${data.current_month.month_name} progress`}>
        <CurrentMonthProgress progress={data.month_progress} monthName={data.current_month.month_name} />
      </SectionCard>

      <SectionCard title="Best & worst months">
        <BestWorstMonths best={data.best_months} worst={data.worst_months} />
      </SectionCard>

      <SectionCard title={`${data.current_month.month_name} — year-by-year returns`}>
        <YearByYearPills data={data.year_by_year} />
      </SectionCard>

      <SectionCard title="Average monthly return — historical">
        <SeasonalityHeatmap months={data.months} currentMonth={data.current_month.month} />
      </SectionCard>

      <SectionCard title="Nifty relative seasonality">
        <p className="-mt-2 mb-3 text-xs" style={{ color: "var(--text-secondary)" }}>
          Alpha = stock return − Nifty return. A genuine edge means the stock outperforms the market in this month.
        </p>
        <NiftyRelativeTable data={data.nifty_relative} currentMonth={data.current_month.month} />
      </SectionCard>

      <SectionCard title="Month-by-month detail">
        <MonthDetailGrid months={data.months} currentMonth={data.current_month.month} />
      </SectionCard>
    </div>
  );
}

function CanonicalSeasonalityView({ months }: { months: SeasonalityMonth[] }) {
  const currentMonth = new Date().getMonth() + 1;
  const current = months.find((month) => month.month === currentMonth) ?? null;
  const ranked = months.filter((month) => month.status === "READY" && month.sample_tier !== "INSUFFICIENT");
  const best = [...ranked].sort((a, b) => b.avg_return - a.avg_return).slice(0, 3);
  const worst = [...ranked].sort((a, b) => a.avg_return - b.avg_return).slice(0, 3);

  return (
    <div className="space-y-6">
      <GlassCard>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
              Canonical seasonality
            </p>
            <h3 className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
              Completed-month history
            </h3>
          </div>
          {current?.sample_tier && (
            <Badge tone={current.sample_tier === "ESTABLISHED" ? "up" : current.sample_tier === "PROVISIONAL" ? "warning" : "dim"}>
              {current.sample_tier}
            </Badge>
          )}
        </div>

        {current ? (
          <div className="mt-4 grid gap-3 border-t pt-4 sm:grid-cols-4" style={{ borderColor: "var(--border)" }}>
            <SeasonalityMetric label="Current month" value={current.month_name} />
            <SeasonalityMetric label="Average return" value={`${current.avg_return >= 0 ? "+" : ""}${current.avg_return.toFixed(2)}%`} />
            <SeasonalityMetric label="Positive frequency" value={`${current.win_rate.toFixed(0)}%`} />
            <SeasonalityMetric label="Completed samples" value={String(current.years)} />
          </div>
        ) : (
          <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>
            The current month has no completed historical sample yet.
          </p>
        )}

        <p className="mt-4 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
          The detailed legacy table is unavailable for this symbol, so this page uses the canonical completed-month engine. The forming month is excluded from its own history, and insufficient samples do not enter Best/Worst rankings.
        </p>
      </GlassCard>

      <SectionCard title="Best & worst eligible months">
        <BestWorstMonths best={best} worst={worst} />
      </SectionCard>

      <SectionCard title="Average monthly return — completed samples">
        <SeasonalityHeatmap months={months} currentMonth={currentMonth} />
      </SectionCard>

      <SectionCard title="Month-by-month sample quality">
        <MonthDetailGrid months={months} currentMonth={currentMonth} />
      </SectionCard>
    </div>
  );
}

function SeasonalityMetric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>{label}</p>
      <p className="mt-1 text-sm font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>{value}</p>
    </div>
  );
}
