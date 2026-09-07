import Link from "next/link";
import { SolidTile } from "@/components/ui/SolidTile";
import { OutcomeLine } from "@/components/stock-profile/delivery/OutcomeLine";
import { formatSnapshotDate } from "@/components/stock-profile/delivery/formatSnapshotDate";
import { similarityPct, triggerLabel } from "./scanFormat";
import type { PatternAlertRow } from "@/types/pattern-alerts";

export function StrongMatchCard({ row }: { row: PatternAlertRow }) {
  return (
    <Link href={`/research/stock-profile/${row.symbol}?tab=Delivery`}>
      <SolidTile className="cursor-pointer transition-colors hover:border-[color-mix(in_srgb,var(--accent-up)_45%,var(--border))]">
        <div className="flex items-center justify-between gap-2">
          <span className="font-[family-name:var(--font-heading)] text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {row.symbol}
          </span>
          <span className="text-xs font-medium" style={{ color: "var(--accent-up-text)" }}>
            {similarityPct(row.distance)}% similar
          </span>
        </div>
        <div className="mt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>
          {triggerLabel(row)} · matched {formatSnapshotDate(row.match_date)}
        </div>
        <div className="mt-3 border-t pt-2" style={{ borderColor: "var(--border)" }}>
          <OutcomeLine outcome={row.outcome} />
        </div>
      </SolidTile>
    </Link>
  );
}
