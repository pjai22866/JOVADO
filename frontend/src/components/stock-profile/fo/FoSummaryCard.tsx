import { GlassCard } from "@/components/ui/GlassCard";
import type { FoSummary } from "@/types/stock-profile";

// Same pattern as DeliverySummaryCard.tsx / SeasonalitySummaryCard.tsx:
// backend computes headline + sentence + tone, this just applies
// tone-driven color/glow.
export function FoSummaryCard({ summary }: { summary: FoSummary }) {
  const color = summary.tone === "up" ? "var(--accent-up-text)" : summary.tone === "down" ? "var(--down-text)" : "var(--text-primary)";

  return (
    <GlassCard glow={summary.tone === "up" ? "teal" : summary.tone === "down" ? "red" : "none"}>
      <p className="text-sm font-medium" style={{ color }}>
        {summary.sentence}
      </p>
    </GlassCard>
  );
}
