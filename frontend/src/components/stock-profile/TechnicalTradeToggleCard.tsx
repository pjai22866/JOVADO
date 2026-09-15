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
    <GlassCard className="flex flex-col">
      <div className="mb-3 flex shrink-0 gap-1" role="tablist" aria-label="Research review">
        <button
          type="button"
          onClick={() => setTab("technical")}
          role="tab"
          aria-selected={tab === "technical"}
          aria-controls="research-technical-panel"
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
          role="tab"
          aria-selected={tab === "trade-setup"}
          aria-controls="research-trade-setup-panel"
          className="rounded-full px-3.5 py-1.5 text-xs font-medium"
          style={{
            backgroundColor: tab === "trade-setup" ? "var(--accent-dim)" : "transparent",
            color: tab === "trade-setup" ? "var(--accent-up-text)" : "var(--text-secondary)",
          }}
        >
          Trade setup
        </button>
      </div>
      <div
        id={tab === "technical" ? "research-technical-panel" : "research-trade-setup-panel"}
        role="tabpanel"
        className="min-h-0 flex-1"
      >
        {tab === "technical" ? technical : tradeSetup}
      </div>
    </GlassCard>
  );
}
