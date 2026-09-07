"use client";

import { useState, type ReactNode } from "react";
import { GlassCard } from "@/components/ui/GlassCard";

type Tab = "technical" | "trade-setup";

// The single outer GlassCard for the chart row's narrow (~35%) column —
// TechnicalSummaryCard/TradeSetupCard render content only (no GlassCard
// of their own) so this is one bordered box, matching PriceChart's own
// single-card structure. Without that, the two cards' borders started
// and ended at different heights and couldn't align top or bottom no
// matter how spacing was tuned.
export function TechnicalTradeToggleCard({ technical, tradeSetup }: { technical: ReactNode; tradeSetup: ReactNode }) {
  const [tab, setTab] = useState<Tab>("technical");

  return (
    <GlassCard className="flex h-[684px] flex-col">
      <div className="mb-3 flex shrink-0 gap-1">
        <button
          type="button"
          onClick={() => setTab("technical")}
          className="rounded-full px-3.5 py-1.5 text-xs font-medium"
          style={{
            backgroundColor: tab === "technical" ? "var(--accent-dim)" : "transparent",
            color: tab === "technical" ? "var(--accent-up-text)" : "var(--text-secondary)",
          }}
        >
          Technical
        </button>
        <button
          type="button"
          onClick={() => setTab("trade-setup")}
          className="rounded-full px-3.5 py-1.5 text-xs font-medium"
          style={{
            backgroundColor: tab === "trade-setup" ? "var(--accent-dim)" : "transparent",
            color: tab === "trade-setup" ? "var(--accent-up-text)" : "var(--text-secondary)",
          }}
        >
          Trade setup
        </button>
      </div>
      {/* Fixed to match PriceChart's own rendered height (toolbar + 520px
          chart + zoom row + padding) so the two cards' tops AND bottoms
          line up as one visual row — a taller Trade Setup tab scrolls
          internally here instead of stretching this card past the
          chart's height. */}
      <div className="min-h-0 flex-1 overflow-y-auto">{tab === "technical" ? technical : tradeSetup}</div>
    </GlassCard>
  );
}
