"use client";

import { useEffect, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getDeliveryVolume } from "@/lib/api";
import type { ChartJumpTarget, DailyCandleContextInfo, DeliveryVolumeResponse } from "@/types/stock-profile";
import type { ContextVerdictInfo } from "@/types/stock-profile";
import { DeliveryVolumeKpiRow } from "./DeliveryVolumeKpiRow";
import { DeliverySummaryCard } from "./DeliverySummaryCard";
import { AccumulationDistributionCalendar } from "./AccumulationDistributionCalendar";
import { ObvSummary } from "./ObvSummary";
import { VolumeProfileSummary } from "./VolumeProfileSummary";
import { DeliveryHistoryHeader, WeeklyDeliverySpark, MonthlyDeliverySpark } from "./DeliveryHistorySummary";
import { VolumeActivityChart } from "./VolumeActivityChart";
import { BreakoutRetracementCard } from "./BreakoutRetracementCard";
import { CandleSnapshotSection } from "./CandleSnapshotSection";
import { ContextVerdictCard } from "../ContextVerdictCard";
import { DailyCandleContextCard } from "./DailyCandleContextCard";

function SectionCard({
  title,
  children,
  fillHeight,
}: {
  title: string;
  children: React.ReactNode;
  fillHeight?: boolean;
}) {
  return (
    <GlassCard className={fillHeight ? "flex h-full flex-col" : undefined}>
      <h3
        className="mb-4 shrink-0 font-[family-name:var(--font-heading)] text-lg font-semibold"
        style={{ color: "var(--text-primary)" }}
      >
        {title}
      </h3>
      {fillHeight ? <div className="flex flex-1 flex-col justify-center">{children}</div> : children}
    </GlassCard>
  );
}

export function DeliveryVolumeTab({
  symbol,
  participation,
  verdict,
  dailyCandleContext,
  onJumpToChart,
}: {
  symbol: string;
  participation: import("@/types/stock-profile").MarketParticipation | null;
  verdict?: ContextVerdictInfo;
  dailyCandleContext?: DailyCandleContextInfo | null;
  onJumpToChart?: (target: ChartJumpTarget) => void;
}) {
  const [data, setData] = useState<DeliveryVolumeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Guards against a slow, now-superseded request overwriting fresher
  // state — same pattern as PriceChart.tsx. Stale data just stays
  // visible until the new fetch resolves, no flash back to loading.
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getDeliveryVolume(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load delivery/volume data.");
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
      {verdict
        ? <ContextVerdictCard title="Delivery · canonical verdict" verdict={verdict} />
        : <DeliverySummaryCard summary={data.summary} />}

      {verdict && (
        <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
          Supporting history below is imported detail. The canonical verdict above owns freshness and trend alignment
          {verdict.confirmed_through ? ` through ${verdict.confirmed_through}` : ""}.
        </p>
      )}

      {dailyCandleContext && <DailyCandleContextCard context={dailyCandleContext} />}

      <GlassCard>
        <DeliveryVolumeKpiRow data={data.kpi_row} participation={participation} />
      </GlassCard>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <SectionCard title="On-Balance Volume" fillHeight>
          <ObvSummary symbol={symbol} />
        </SectionCard>
        <SectionCard title="Volume Profile" fillHeight>
          <VolumeProfileSummary profile={data.volume_profile} />
        </SectionCard>
      </div>

      <SectionCard title="Accumulation / Distribution — last 15 days">
        <AccumulationDistributionCalendar days={data.accumulation_distribution} />
      </SectionCard>

      <DeliveryHistoryHeader history={data.delivery_pct_history} trend={data.kpi_row.delivery_trend_5v15} />

      <SectionCard title="Weekly Delivery">
        <WeeklyDeliverySpark history={data.delivery_pct_history} />
      </SectionCard>

      <SectionCard title="Monthly Delivery">
        <MonthlyDeliverySpark history={data.delivery_pct_history} />
      </SectionCard>

      <SectionCard title="Volume Activity — last 21 days">
        <VolumeActivityChart days={data.volume_activity_21d} />
      </SectionCard>

      <BreakoutRetracementCard symbol={symbol} />

      <CandleSnapshotSection symbol={symbol} onJumpToChart={onJumpToChart} />
    </div>
  );
}
