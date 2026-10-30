"use client";

import { useEffect, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getFoSnapshot } from "@/lib/api";
import type { ContextVerdictInfo, FoSnapshot } from "@/types/stock-profile";
import { FoNotEligible } from "./FoNotEligible";
import { FuturesOiBuildupCard } from "./FuturesOiBuildupCard";
import { OptionsSnapshotCard } from "./OptionsSnapshotCard";
import { RolloverCard } from "./RolloverCard";
import { OiPriceHistoryChart } from "./OiPriceHistoryChart";
import { PcrHistoryChart } from "./PcrHistoryChart";
import { OiBuildupHistoryChart } from "./OiBuildupHistoryChart";
import { StrikeOiChangeChart } from "./StrikeOiChangeChart";
import { ContextVerdictCard } from "../ContextVerdictCard";
import { FnoRestrictionsPanel } from "@/components/fno/FnoRestrictions";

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

export function FoDataTab({ symbol, verdict }: { symbol: string; verdict?: ContextVerdictInfo }) {
  const [loaded, setLoaded] = useState<{ symbol: string; snapshot: FoSnapshot | null; error: string | null } | null>(null);
  const snapshot = loaded?.symbol === symbol ? loaded.snapshot : null;
  const error = loaded?.symbol === symbol ? loaded.error : null;
  useEffect(() => {
    let cancelled = false;
    getFoSnapshot(symbol)
      .then((snapshot) => { if (!cancelled) setLoaded({ symbol, snapshot, error: null }); })
      .catch((e) => {
        if (!cancelled) setLoaded({ symbol, snapshot: null, error: e instanceof ApiError ? e.message : "Couldn't load F&O data." });
      });
    return () => { cancelled = true; };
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
      <div className="space-y-6">
        {verdict && <ContextVerdictCard title="F&amp;O · canonical verdict" verdict={verdict} />}
        {!verdict && (
          <GlassCard>
            <FoNotEligible symbol={symbol} />
          </GlassCard>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <FnoRestrictionsPanel symbol={symbol} />
      {verdict && <ContextVerdictCard title="F&amp;O · canonical verdict" verdict={verdict} />}

      {verdict && (
        <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
          Supporting derivatives detail below uses the latest imported session. The canonical verdict above owns freshness
          {verdict.confirmed_through ? ` through ${verdict.confirmed_through}` : ""}.
        </p>
      )}

      {snapshot.futures_buildup && (
        <SectionCard title="Futures — OI Buildup · latest imported session">
          <FuturesOiBuildupCard data={snapshot.futures_buildup} showSignal={!verdict} />
        </SectionCard>
      )}

      {snapshot.options && (
        <SectionCard title="Options — PCR, Max Pain & Chain">
          <OptionsSnapshotCard data={snapshot.options} showInterpretation={false} />
        </SectionCard>
      )}

      {snapshot.rollover && (
        <SectionCard title="Rollover">
          <RolloverCard data={snapshot.rollover} showSignal={false} />
        </SectionCard>
      )}

      <SectionCard title="OI vs Price History (60 days)" caption="Diverging trends can signal a potential reversal">
        <OiPriceHistoryChart symbol={symbol} />
      </SectionCard>

      <SectionCard title="PCR History (30 days)" caption="Compare PCR with this stock's own history; it is positioning context, not a trigger">
        <PcrHistoryChart symbol={symbol} />
      </SectionCard>

      <SectionCard
        title="OI classification history (30 days)"
        caption={verdict
          ? "Shared materiality rules; expiry transitions are excluded from comparison"
          : "Daily signal classification — spot trend shifts visually"}
      >
        <OiBuildupHistoryChart symbol={symbol} />
      </SectionCard>

      <SectionCard title="Strike-Wise OI Change · latest imported session" caption="Where positioning changed in the latest confirmed derivatives snapshot">
        <StrikeOiChangeChart symbol={symbol} />
      </SectionCard>
    </div>
  );
}
