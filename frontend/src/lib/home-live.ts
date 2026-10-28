import type { BreadthSnapshot } from "./home-breadth";
import type { HomeQuote } from "./home-health";

export type CurrentStock = {
  symbol: string; price?: number; close?: number; change_pct?: number; chg_pct?: number;
  as_of?: string; sector?: string; industry?: string; turnover_proxy?: number;
  vs_nifty_pp?: number | null; vs_sector_pp?: number | null; sector_index?: string | null;
  relative_volume?: number | null; relative_volume_sessions?: number; relative_volume_scope?: string;
  day_open?: number | null; day_high?: number | null; day_low?: number | null; previous_close?: number | null; volume?: number | null;
  vwap?: number | null; above_vwap?: boolean | null;
};
export type CurrentIndex = HomeQuote & { category?: string; series?: number[]; daily_history?: {as_of:string;price:number}[] };
export type CurrentSector = {
  index_name: string; change_pct: number; relative_move_pct: number; as_of: string;
  leaders: CurrentStock[]; draggers: CurrentStock[]; member_covered: number; member_total: number;
};
export type BreadthPoint = {
  as_of: string; advancing_share: number; advances: number; declines: number;
  unchanged: number; covered: number; universe: number;
};
export type HomeLive = BreadthSnapshot & {
  mode?: "CLOSING"; members?: Record<string,string[]>; fresh?: boolean; previous_session?: string;
  indices?: CurrentIndex[]; stocks?: CurrentStock[]; heatmap?: CurrentStock[];
  sectors?: { all: CurrentSector[]; leaders: CurrentSector[]; laggards: CurrentSector[]; scope?: string };
  movement?: { series: { name: string; points: { as_of: string; price: number }[] }[]; sectors: { name: string; move_5m: number | null; move_15m: number | null }[]; scope: string };
  history?: BreadthPoint[]; acquisition_seconds?: number; heatmap_scope?: string;
};
export type FnoPriority = {
  level: "REVIEW_FIRST" | "WATCH" | "CAUTION" | "UNAVAILABLE";
  label: string; sort_order: number; reasons: string[];
  checks?: { label?: string; name?: string; state?: string; detail?: string }[];
  thresholds?: { min_current_session_turnover_proxy_inr?: number };
  scope?: string;
};
export type CurrentFuture = {
  symbol: string; expiry: string; as_of: string; previous_session: string;
  price_change_pct: number | null; oi_change_pct: number | null; group: string;
  rollover_window: boolean; quote_as_of?: string; reason?: string; priority?: FnoPriority;
  classification_verified?: boolean; expected_previous_session?: string;
};
export type FnoLive = {
  rows: CurrentFuture[]; usable: boolean; status: string; cache_status: string;
  session_date?: string; is_market_open?: boolean;
  classification_covered?: number; classification_unverified?: number;
  as_of?: string; checked_at?: string; refreshing?: boolean; reason?: string; scope?: string;
};

/** Current panels never substitute a saved completed-session observation. */
export function usableHomeLive(value: HomeLive | FnoLive | null, failed = false, now = Date.now()): boolean {
  const stamp = Date.parse(value?.checked_at || "");
  const today = new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).format(now);
  return !!value?.usable && value.is_market_open === true && value.session_date === today && !failed && value.cache_status === "READY"
    && Number.isFinite(stamp) && stamp <= now && now - stamp <= 45000;
}
