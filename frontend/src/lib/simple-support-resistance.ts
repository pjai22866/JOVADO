import type { CanonicalResearchReport, ResearchTimeframe } from "../types/research-v2.ts";

/** Projection only: the backend owns zone selection, lifecycle and prices. */
export function simpleFrame(report: CanonicalResearchReport, timeframe: ResearchTimeframe) {
  const source = report.simple_support_resistance;
  if (!source || source.snapshot_id !== report.snapshot_id) return null;
  return source.timeframes.find(item => item.timeframe === timeframe) ?? null;
}

export function simpleSelectedZones(report: CanonicalResearchReport, timeframe: ResearchTimeframe) {
  const frame = simpleFrame(report, timeframe);
  return frame?.status === "READY" ? [frame.support, frame.resistance].filter(zone => zone !== null) : [];
}
