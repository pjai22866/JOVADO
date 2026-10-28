export type FeedHealth = { colour: "GREEN" | "YELLOW" | "RED"; label: string; code: string; detail: string };
export type HomeQuote = { name: string; price: number | null; change_pct: number | null; status: string; as_of?: string; unit?: string; provider?: string; reason?: string; contract?: string; series?: number[]; day_high?: number; day_low?: number; history_provider?: string; history_status?: string; history_as_of?: string; health?: FeedHealth; reference_check?: { status: string; date?: string; usdinr?: number; difference_pct?: number; scope: string } };
export function feedHealth(row: HomeQuote, failed = false, now = Date.now()): FeedHealth {
  if (failed) return { colour: "YELLOW", label: "Review", code: "STALE", detail: "Refresh failed; the retained observation is not confirmed current." };
  const age = now - Date.parse(row.as_of || "");
  if (row.status !== "EOD" && row.health?.colour === "GREEN" && (!Number.isFinite(age) || age < 0 || age > 300000))
    return { colour: "YELLOW", label: "Review", code: "STALE", detail: "Quote is older than five minutes or its time cannot be verified. See its observation time." };
  return row.health || { colour: row.price === null ? row.status === "PENDING" ? "YELLOW" : "RED" : "YELLOW", label: row.status === "PENDING" ? "Updating" : row.price === null ? "Missing" : "Review", code: "UNVERIFIED", detail: "Current feed health has not been verified." };
}
