import Link from "next/link";
import { SolidTile } from "@/components/ui/SolidTile";
import { HEADLINE_TONE } from "@/components/stock-profile/delivery/DeliverySummaryCard";
import type { StaircaseAlertRow } from "@/types/staircase-alerts";

function triggerReason(row: StaircaseAlertRow): string {
  const staircasePart = row.staircase_active ? `Delivery staircase, ${row.staircase_days}d` : null;
  const votePart = row.trigger_type === "vote" || row.trigger_type === "both" ? "Unanimous bullish vote" : null;
  return [staircasePart, votePart].filter(Boolean).join(" + ");
}

export function AccumulationSignalCard({ row }: { row: StaircaseAlertRow }) {
  const tone = HEADLINE_TONE[row.vote_headline] ?? "neutral";
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : "var(--text-primary)";

  return (
    <Link href={`/research/stock-profile/${row.symbol}?tab=Delivery`}>
      <SolidTile className="cursor-pointer transition-colors hover:border-[color-mix(in_srgb,var(--accent-up)_45%,var(--border))]">
        <div className="flex items-center justify-between gap-2">
          <span className="font-[family-name:var(--font-heading)] text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {row.symbol}
          </span>
          <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
            {triggerReason(row)}
          </span>
        </div>
        <p className="mt-2 text-xs font-medium" style={{ color }}>
          {row.vote_sentence}
        </p>
      </SolidTile>
    </Link>
  );
}
