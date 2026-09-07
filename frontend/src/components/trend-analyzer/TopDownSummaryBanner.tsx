import { GlassCard } from "@/components/ui/GlassCard";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { SIGNAL_TONE, TONE_ACCENT_COLOR, signalLabel } from "./TrendAnalyzerGrid";
import type { HtfBias, TopDownSummary } from "@/types/trend-analyzer";

// Phase 3 UI capstone (approved mockup, 2026-08-26). Full-width banner
// above the chart/5 timeframe cards -- the "headline" answer, not
// another row in the per-timeframe detail below it.
//
// Row 1 STATUS badge reuses SIGNAL_TONE/signalLabel imported from
// TrendAnalyzerGrid -- the EXACT same mapping TimeframeSummaryBox uses,
// not a re-derived copy, per explicit instruction.
//
// Row 2's HTF Bias is the only one of the 4 readout items that gets a
// colored value (bullish=up, bearish=down, transitional/mixed=warning
// -- confirmed same amber as transitional, no new color for "mixed" --
// insufficient=dim). Current Phase/Key Location/Entry Trigger render as
// plain muted text with NO badge coloring (confirmed) -- they're
// descriptive phrases/reused enum values, not tags with an established
// tone vocabulary of their own the way HtfBias's 5-value status has.
function htfBiasTone(status: HtfBias["status"]): BadgeTone {
  if (status === "bullish") return "up";
  if (status === "bearish") return "down";
  if (status === "transitional" || status === "mixed") return "warning";
  return "dim";
}

function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// Price Location's own status values (AT_SUPPORT, NEAR_RESISTANCE, ...)
// are shown verbatim in its own CheckRow badge, but this banner is a
// different register (a headline, not a detail row) -- humanized here
// ("At support") for readability, not duplicating that raw enum look.
function humanize(s: string): string {
  return capitalize(s.replace(/_/g, " ").toLowerCase());
}

export function TopDownSummaryBanner({ summary }: { summary: TopDownSummary }) {
  const statusTone = SIGNAL_TONE[summary.status];
  const biasTone = htfBiasTone(summary.htf_bias.status);

  return (
    <GlassCard>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={statusTone}>{signalLabel(summary.status)}</Badge>
        <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
          Top-down · all timeframes
        </span>
      </div>
      <div className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div>
          <p className="text-[9px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
            HTF Bias
          </p>
          <p className="text-sm font-medium" style={{ color: TONE_ACCENT_COLOR[biasTone] }}>
            {capitalize(summary.htf_bias.status)}
            {summary.htf_bias.basis && (
              <span className="ml-1 text-[10px] font-normal" style={{ color: "var(--text-secondary)" }}>
                ({summary.htf_bias.basis})
              </span>
            )}
          </p>
        </div>
        <div>
          <p className="text-[9px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
            Current Phase
          </p>
          <p className="text-sm" style={{ color: "var(--text-primary)" }}>
            {capitalize(summary.current_phase.status)}
          </p>
        </div>
        <div>
          <p className="text-[9px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
            Key Location
          </p>
          <p className="text-sm" style={{ color: "var(--text-primary)" }}>
            {summary.key_location.status ? humanize(summary.key_location.status) : "—"}
          </p>
        </div>
        <div>
          <p className="text-[9px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
            Entry Trigger
          </p>
          <p className="text-sm" style={{ color: "var(--text-primary)" }}>
            {summary.entry_trigger.timeframe
              ? `${humanize(summary.entry_trigger.raw_tag)} (${summary.entry_trigger.timeframe.toUpperCase()})`
              : "No 1H/15m data"}
          </p>
        </div>
      </div>
      <p className="mt-3 text-[11px]" style={{ color: "var(--text-secondary)" }}>
        {summary.detail}
      </p>
    </GlassCard>
  );
}
