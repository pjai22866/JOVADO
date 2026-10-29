import { GlassCard } from "@/components/ui/GlassCard";
import type { SeasonalitySummary } from "@/types/stock-profile";

// Same pattern as DeliverySummaryCard.tsx: backend computes headline +
// sentence, this just applies tone-driven color/glow. Tone comes directly
// from the backend here rather than a headline-string lookup table (the
// approach DeliverySummaryCard uses) — this headline is composed from
// verdict label + reliability suffix, not drawn from a small fixed
// vocabulary, so a text-parsing lookup would be fragile.
export function SeasonalitySummaryCard({ summary }: { summary: SeasonalitySummary }) {
  return (
    <GlassCard glow={summary.tone === "up" ? "teal" : summary.tone === "down" ? "red" : "none"}>
      <SeasonalitySummaryContent summary={summary} />
    </GlassCard>
  );
}

export function SeasonalitySummaryContent({ summary }: { summary: SeasonalitySummary }) {
  const color = summary.tone === "up" ? "var(--accent-up-text)" : summary.tone === "down" ? "var(--down-text)" : "var(--text-primary)";

  return (
      <p className="text-sm font-medium" style={{ color }}>
        {summary.sentence}
      </p>
  );
}
