"use client";

import { useEffect, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getFoSnapshot } from "@/lib/api";
import type { FoSnapshot } from "@/types/stock-profile";
import { FoNotEligible } from "./FoNotEligible";
import { FoSummaryCard } from "./FoSummaryCard";
import { FuturesOiBuildupCard } from "./FuturesOiBuildupCard";
import { OptionsSnapshotCard } from "./OptionsSnapshotCard";
import { RolloverCard } from "./RolloverCard";
import { OiPriceHistoryChart } from "./OiPriceHistoryChart";
import { PcrHistoryChart } from "./PcrHistoryChart";
import { OiBuildupHistoryChart } from "./OiBuildupHistoryChart";
import { StrikeOiChangeChart } from "./StrikeOiChangeChart";

function SectionCard({ title, caption, children }: { title: string; caption?: string; children: React.ReactNode }) {
  return (
    <GlassCard>
      <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        {title}
      </h3>
      {caption && (
        <p className="-mt-0.5 mb-3 text-xs" style={{ color: "var(--text-secondary)" }}>
          {caption}
        </p>
      )}
      <div className={caption ? "" : "mt-4"}>{children}</div>
    </GlassCard>
  );
}

export function FoDataTab({ symbol }: { symbol: string }) {
  const [snapshot, setSnapshot] = useState<FoSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getFoSnapshot(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setSnapshot(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load F&O data.");
        setSnapshot(null);
      });
  }, [symbol]);

  if (error) {
    return (
      <p className="text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }

  if (!snapshot) {
    return (
      <div className="space-y-6">
        {[0, 1].map((i) => (
          <div key={i} className="animate-pulse rounded-2xl" style={{ height: 160, backgroundColor: "var(--surface)" }} />
        ))}
      </div>
    );
  }

  if (!snapshot.available) {
    return (
      <GlassCard>
        <FoNotEligible symbol={symbol} />
      </GlassCard>
    );
  }

  return (
    <div className="space-y-6">
      {snapshot.summary && <FoSummaryCard summary={snapshot.summary} />}

      {snapshot.futures_buildup && (
        <SectionCard title="Futures — OI Buildup">
          <FuturesOiBuildupCard data={snapshot.futures_buildup} />
        </SectionCard>
      )}

      {snapshot.options && (
        <SectionCard title="Options — PCR, Max Pain & Chain">
          <OptionsSnapshotCard data={snapshot.options} />
        </SectionCard>
      )}

      {snapshot.rollover && (
        <SectionCard title="Rollover">
          <RolloverCard data={snapshot.rollover} />
        </SectionCard>
      )}

      <SectionCard title="OI vs Price History (60 days)" caption="Diverging trends can signal a potential reversal">
        <OiPriceHistoryChart symbol={symbol} />
      </SectionCard>

      <SectionCard title="PCR History (30 days)" caption="Rising PCR = bearish sentiment building (contrarian bullish) · 1.3+ oversold · 0.7- overbought">
        <PcrHistoryChart symbol={symbol} />
      </SectionCard>

      <SectionCard title="OI Buildup Signal History (30 days)" caption="Daily signal classification — spot trend shifts visually">
        <OiBuildupHistoryChart symbol={symbol} />
      </SectionCard>

      <SectionCard title="Strike-Wise OI Change (today)" caption="Where positioning is building right now">
        <StrikeOiChangeChart symbol={symbol} />
      </SectionCard>
    </div>
  );
}
