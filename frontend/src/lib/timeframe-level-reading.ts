import type { CanonicalResearchReport, CanonicalLevelZone, NumericValue, ResearchTimeframe } from "../types/research-v2.ts";

export function finiteLevel(value: NumericValue | null | undefined): number | null {
  if (value == null || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/** Project the server's selection; never select a different zone in the UI. */
export function timeframeLevels(report: CanonicalResearchReport, timeframe: ResearchTimeframe) {
  const frame = report.reports.support_resistance.timeframes.find(item => item.timeframe === timeframe);
  const validation = report.level_validation?.version === "jovado-level-validation-1.1.0"
    ? report.level_validation.timeframes.find(item => item.timeframe === timeframe) : undefined;
  const valid = (zone: CanonicalLevelZone | null | undefined, role: "SUPPORT" | "RESISTANCE") => {
    if (validation?.status === "FAILED" || validation?.status === "UNAVAILABLE" || frame?.status !== "READY" || !zone || zone.timeframe !== timeframe || zone.current_role !== role
      || ["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle)) return null;
    const lower = finiteLevel(zone.lower), upper = finiteLevel(zone.upper);
    return lower != null && upper != null && lower > 0 && upper >= lower ? zone : null;
  };
  const support = valid(frame?.selected?.nearest_support, "SUPPORT");
  const resistance = valid(frame?.selected?.nearest_resistance, "RESISTANCE");
  const overlap = !!(support && resistance && Math.max(Number(support.lower), Number(resistance.lower)) <= Math.min(Number(support.upper), Number(resistance.upper)));
  return {
    frame, validation, nearest_support: support, nearest_resistance: resistance,
    next_major_support: valid(frame?.selected?.next_major_support, "SUPPORT"),
    next_major_resistance: valid(frame?.selected?.next_major_resistance, "RESISTANCE"),
    overlap,
    bullishAbove: finiteLevel(resistance?.breakout_acceptance_close),
    bearishBelow: finiteLevel(support?.invalidation_close),
  };
}

export function timeframeReadiness(report: CanonicalResearchReport, timeframe: ResearchTimeframe) {
  const levels = timeframeLevels(report, timeframe);
  const lane = report.strategy_registry?.lanes.find(item => item.timeframe === timeframe);
  if (levels.validation?.status === "FAILED") return { label: "CALCULATION MISMATCH", detail: "Level checks found a mismatch. These ranges are withheld until the evidence is corrected.", tone: "warning" as const };
  if (!levels.validation) return { label: "CHECKS PENDING", detail: "This saved report has no calculation audit. Refresh the analysis before relying on these reference levels.", tone: "warning" as const };
  if (levels.frame?.status !== "READY" || levels.validation.status === "UNAVAILABLE") return { label: "DATA UNAVAILABLE", detail: levels.frame?.reason ?? "Confirmed timeframe data is unavailable.", tone: "dim" as const };
  if (levels.overlap) return { label: "ZONES OVERLAP", detail: "Support and resistance overlap. Wait for a confirmed close outside this area and fresh setup confirmation.", tone: "warning" as const };
  if (lane?.conflict) return { label: "CONFLICTING SETUPS", detail: "This timeframe has opposing setups. Review their confirmation gates before considering an entry.", tone: "warning" as const };
  const id = lane?.preferred_candidate_id ?? lane?.focus_candidate_id;
  const candidate = lane?.candidates.find(item => item.candidate_id === id);
  if (candidate?.entry_ready) return {
    label: `${candidate.direction} SETUP READY`,
    detail: `${candidate.headline.replace(/[.!?]+$/, "")}. This is a ${timeframe} setup; the primary stock plan remains ${report.trade_setup.state.replaceAll("_", " ").toLowerCase()}.`,
    tone: "warning" as const,
  };
  if (candidate) return { label: "WAIT FOR CONFIRMATION", detail: candidate.blockers[0] ?? candidate.pending_confirmations[0] ?? candidate.headline, tone: "warning" as const };
  return { label: "LEVELS FOR REVIEW", detail: "Observe the support and resistance ranges below. A zone touch alone does not confirm an entry.", tone: "neutral" as const };
}

export function levelReviewNotes(flags: string[]): string[] {
  return [...new Set(flags.map(flag => {
    if (flag.includes("selected_support_resistance_overlap")) return "The selected support and resistance overlap";
    if (flag.includes("membership_unknown") || flag.includes("exact_date_reference_unavailable")) return "Some dated session references are missing";
    if (flag.includes("calendar_coverage_unavailable")) return "Older exchange calendar coverage is incomplete";
    if (flag.includes("adjustment_unverified")) return "The provider's price-adjustment basis is not independently verified";
    return "Some input data needs review";
  }))];
}
