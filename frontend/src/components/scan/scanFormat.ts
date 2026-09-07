import type { PatternAlertRow } from "@/types/pattern-alerts";

// Same distance -> intuitive percentage conversion already used on the
// Delivery tab's own snapshot cards — 0 distance = 100%, decaying
// smoothly, never negative.
export function similarityPct(distance: number): number {
  return Math.round((100 / (1 + distance)) * 10) / 10;
}

export function triggerLabel(row: PatternAlertRow): string {
  const parts: string[] = [];
  if (row.trigger_type === "shock_ratio" || row.trigger_type === "both") {
    if (row.shock_ratio !== null) parts.push(`Shock ${row.shock_ratio}x`);
  }
  if (row.trigger_type === "abs_delivery" || row.trigger_type === "both") {
    if (row.delivery_pct !== null) parts.push(`Deliv ${row.delivery_pct}%`);
  }
  return parts.join(" + ");
}

// SMA context text (2026-08-27) -- read straight off close/sma_50/
// sma_200, the same raw values the backend's own above_sma_50/
// above_sma_200 filter predicates compare (pattern_alerts.py), not a
// second copy of that comparison rule -- if Jaimin refines what
// "above" means later, this label and the filter still agree because
// they're reading the same fields the same way. null sma_50/sma_200
// (insufficient history) is silently omitted from the label rather
// than guessed at, same honest-degradation convention as the rest of
// this table. Returns null (render nothing) when neither condition
// holds, rather than an empty-feeling "Below both SMAs" line no one
// asked for.
export function smaContextLabel(row: PatternAlertRow): string | null {
  const above50 = row.sma_50 != null && row.close > row.sma_50;
  const above200 = row.sma_200 != null && row.close > row.sma_200;
  if (above50 && above200) return "Above 50 & 200 SMA";
  if (above50) return "Above 50 SMA";
  if (above200) return "Above 200 SMA";
  return null;
}
