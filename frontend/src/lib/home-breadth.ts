export type BreadthSnapshot = {
  status: string; usable: boolean; cache_status: string; is_market_open: boolean;
  session_date?: string; checked_at?: string; as_of?: string; oldest_quote_at?: string;
  advances: number; declines: number; unchanged: number; covered: number; universe: number;
  mapped?: number; excluded?: number; scope?: string; reason?: string; refreshing?: boolean;
};

export function usableBreadth(value: BreadthSnapshot | null, failed = false, now = Date.now()): value is BreadthSnapshot {
  if (!value || failed || !value.usable || !value.is_market_open || value.cache_status !== "READY" || !["READY","PARTIAL"].includes(value.status)) return false;
  const today = new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).format(now);
  const checked=Date.parse(value.checked_at || ""), stamp=Date.parse(value.as_of || "");
  const counts=[value.advances,value.declines,value.unchanged,value.covered,value.universe];
  return value.session_date===today && counts.every(n=>Number.isInteger(n) && n>=0) && value.covered>0 && value.covered<=value.universe
    && value.advances+value.declines+value.unchanged===value.covered
    && Number.isFinite(checked) && checked<=now && now-checked<=120000 && Number.isFinite(stamp) && stamp<=now && now-stamp<=300000;
}
