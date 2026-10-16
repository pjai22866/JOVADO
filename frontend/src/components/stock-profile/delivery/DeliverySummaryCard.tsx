import { GlassCard } from "@/components/ui/GlassCard";
import type { DeliverySummary } from "@/types/stock-profile";

export type HeadlineTone = "up" | "down" | "neutral";

export const HEADLINE_TONE: Record<string, HeadlineTone> = {
  "Potential accumulation": "up",
  "Accumulation confirmed": "up",
  "Distribution warning": "down",
  "Rally without participation": "down",
  "Speculative churn": "neutral",
  "No strong participation signal": "neutral",
  "Accumulation likely": "up",
  "Accumulation-leaning, but mixed": "up",
  "Mixed signals": "neutral",
  "Distribution-leaning, but mixed": "down",
  "Distribution risk": "down",
  "No strong pattern detected": "neutral",
  "Limited data for a combined read": "neutral",
};

export function DeliverySummaryCard({ summary }: { summary: DeliverySummary }) {
  const tone = HEADLINE_TONE[summary.headline] ?? "neutral";
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : "var(--text-primary)";

  return (
    <GlassCard glow={tone === "up" ? "teal" : tone === "down" ? "red" : "none"}>
      <p className="text-sm font-medium" style={{ color }}>
        {summary.sentence}
      </p>
    </GlassCard>
  );
}
