"use client";

import { useEffect, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getSeasonalityDetail } from "@/lib/api";
import type { SeasonalityDetail } from "@/types/stock-profile";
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

export function SeasonalityTab({ symbol }: { symbol: string }) {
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

  if (error) {
    return (
      <GlassCard>
        <p className="text-sm" style={{ color: "var(--down-text)" }}>
          {error}
        </p>
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
          Seasonality uses one master historical source. A different calculation is never substituted when it is unavailable.
        </p>
      </GlassCard>
    );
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
      <div className="space-y-1">
        <SeasonalitySummaryCard summary={data.summary} />
        {data.history_through && (
          <p className="px-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            Historical statistics through {data.history_through}. The current month is shown separately as progress only.
          </p>
        )}
      </div>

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
