/** Descriptive agreement of current observations, never a forecast or win score. */
export type MoodQuote = {
  name: string;
  price?: number | null;
  change_pct: number | null;
  status: string;
  as_of?: string;
  health?: { colour: string; code?: string };
  vs_nifty_pp?: number | null; previous_session?: string;
};

export type MoodBreadth = {
  advances: number; declines: number; unchanged: number; covered: number; universe: number;
};

export type LiveMoodInput = {
  session_date?: string;
  usable: boolean;
  cache_status: string;
  is_market_open: boolean;
  checked_at?: string;
  as_of?: string;
  breadth?: MoodBreadth | null;
  nifty?: MoodQuote | null;
  sectors?: MoodQuote[];
  vix?: MoodQuote | null;
};

/** Structural adapter for the shared /home/live snapshot. */
export type MoodSnapshotSource = {
  session_date?: string;
  usable: boolean;
  cache_status: string;
  is_market_open: boolean;
  checked_at?: string;
  as_of?: string;
  advances?: number;
  declines?: number;
  unchanged?: number;
  covered?: number;
  universe?: number;
  indices?: (MoodQuote & { category?: string | null })[];
};

export function liveMoodInput(snapshot: MoodSnapshotSource | null, failed = false): LiveMoodInput | null {
  if (!snapshot) return null;
  const { advances, declines, unchanged, covered, universe } = snapshot;
  const countsPresent = [advances, declines, unchanged, covered, universe].every(n => typeof n === "number");
  const indices = snapshot.indices || [];
  return {
    session_date: snapshot.session_date, usable: snapshot.usable && !failed,
    cache_status: snapshot.cache_status, is_market_open: snapshot.is_market_open,
    checked_at: snapshot.checked_at, as_of: snapshot.as_of,
    breadth: countsPresent ? { advances: advances!, declines: declines!, unchanged: unchanged!, covered: covered!, universe: universe! } : null,
    nifty: indices.find(row => row.name === "Nifty 50") || null,
    vix: indices.find(row => row.name === "India VIX") || null,
    // Keep missing sector quotes in the supplied denominator. The projected
    // sectors.all array contains valid rows only and cannot measure coverage.
    sectors: indices.filter(row => row.category === "Sector"),
  };
}

export type MarketMood = {
  state: "STRONG" | "MIXED" | "WEAK" | "UNKNOWN";
  label: string;
  reason: string | null;
  evidence: string[];
  coverage: { covered: number; universe: number; ratio: number | null; partial: boolean; sectors_covered: number; sectors_supplied: number };
  advance_share: number | null;
  sector_advance_share: number | null;
  breadth_direction: "ADVANCING" | "DECLINING" | "BALANCED" | null;
  nifty_direction: "UP" | "DOWN" | "FLAT" | null;
  sector_direction: "ADVANCING" | "DECLINING" | "MIXED" | null;
  volatility: "RISING" | "EASING" | "UNCHANGED" | null;
  as_of: string | null;
  valid_until: string | null;
  scope: string;
  methodology: string;
};

// Data eligibility guards, not trading-signal or market-confidence thresholds.
export const MARKET_MOOD_COVERAGE = { minimumStocks: 30, minimumUniverseShare: 0.5, minimumSectors: 3, minimumSectorShare: 0.5 } as const;
export const MARKET_MOOD_METHOD = "Current-session sign agreement: advancing/declining covered stocks, Nifty direction, and an absolute majority of covered sector indices. Data guards: at least 30 moving stocks and half the stored universe covered; at least three fresh sector indices and half the supplied sector set. No weighted score, forecast, or win probability.";
const ACQUISITION_MAX_AGE_MS = 45000;
const QUOTE_ALIGNMENT_MAX_MS = 120000;
const finite = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);

export function indiaSessionDate(time: number): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" }).format(time);
}

export function currentMoodQuote(row: MoodQuote | null | undefined, session: string, now = Date.now()): row is MoodQuote {
  if (!row || row.status !== "SNAPSHOT" || row.health?.colour !== "GREEN" || ![undefined,"UPDATED"].includes(row.health.code) || !finite(row.change_pct)) return false;
  if (row.price !== undefined && (!finite(row.price) || row.price <= 0)) return false;
  const stamp = Date.parse(row.as_of || "");
  return Number.isFinite(stamp) && stamp <= now && now-stamp <= 300000 && indiaSessionDate(stamp) === session;
}

export function assessMarketMood(input: LiveMoodInput | null, now = Date.now()): MarketMood {
  const breadth = input?.breadth;
  const stockCounts = breadth ? [breadth.advances,breadth.declines,breadth.unchanged,breadth.covered,breadth.universe] : [];
  const validCounts = !!breadth && stockCounts.every(n => finite(n) && Number.isInteger(n) && n >= 0)
    && breadth.covered > 0 && breadth.covered <= breadth.universe
    && breadth.advances+breadth.declines+breadth.unchanged === breadth.covered;
  const session = input?.session_date;
  const supplied = [...new Map((input?.sectors || []).map(row => [row.name.trim().toUpperCase(),row])).values()];
  const niftyStamp = Date.parse(input?.nifty?.as_of || "");
  const aligned = (row: MoodQuote) => Number.isFinite(niftyStamp) && Math.abs(Date.parse(row.as_of || "")-niftyStamp) <= QUOTE_ALIGNMENT_MAX_MS;
  const sectors = session ? supplied.filter(row => currentMoodQuote(row,session,now) && aligned(row)) : [];
  const ratio = validCounts ? breadth!.covered/breadth!.universe : null;
  const report: MarketMood = {
    state:"UNKNOWN",label:"Awaiting current data",reason:null,evidence:[],
    coverage:{ covered:validCounts ? breadth!.covered : 0,universe:validCounts ? breadth!.universe : 0,ratio,partial:validCounts ? breadth!.covered<breadth!.universe : true,sectors_covered:sectors.length,sectors_supplied:supplied.length },
    advance_share:null,sector_advance_share:null,breadth_direction:null,nifty_direction:null,sector_direction:null,volatility:null,
    as_of:input?.as_of || null,valid_until:null,
    scope:"Descriptive context for covered stored-universe stocks and sector indices, not exchange-wide breadth or a trade instruction.",
    methodology:MARKET_MOOD_METHOD,
  };
  const unavailable = (reason:string) => ({...report,reason});
  if (!input) return unavailable("Current-session observations are loading or unavailable.");
  if (!input.is_market_open) return unavailable("No open-session market mood is asserted outside verified NSE trading hours.");
  if (!input.usable || input.cache_status !== "READY") return unavailable("Current-session acquisition is not ready or failed its freshness checks.");
  const checked=Date.parse(input.checked_at || "");
  const observed=Date.parse(input.as_of || "");
  if (!session || session !== indiaSessionDate(now) || !Number.isFinite(checked) || checked > now || now-checked > ACQUISITION_MAX_AGE_MS
    || !Number.isFinite(observed) || observed > now || now-observed > 300000 || indiaSessionDate(observed)!==session) return unavailable("A fresh same-session observation is required.");
  if (!validCounts || breadth!.covered < MARKET_MOOD_COVERAGE.minimumStocks || ratio! < MARKET_MOOD_COVERAGE.minimumUniverseShare) return unavailable("Covered current stock data is insufficient for a market-mood label.");
  if (!currentMoodQuote(input.nifty,session,now)) return unavailable("A verified current-session Nifty quote is required.");
  if (sectors.length < MARKET_MOOD_COVERAGE.minimumSectors || sectors.length/supplied.length < MARKET_MOOD_COVERAGE.minimumSectorShare) return unavailable("Too few current sector indices are available to compare market participation.");
  const active = breadth!.advances+breadth!.declines;
  if (active < MARKET_MOOD_COVERAGE.minimumStocks) return unavailable("Too few moving covered stocks are available yet.");
  const sectorUp = sectors.filter(row => row.change_pct! > 0).length;
  const sectorDown = sectors.filter(row => row.change_pct! < 0).length;
  const positive = breadth!.advances > breadth!.declines && input.nifty.change_pct! > 0 && sectorUp > sectors.length/2;
  const negative = breadth!.declines > breadth!.advances && input.nifty.change_pct! < 0 && sectorDown > sectors.length/2;
  const expiry = Math.min(checked+ACQUISITION_MAX_AGE_MS,observed+300000,...[input.nifty,...sectors].map(row => Date.parse(row.as_of!)+300000));
  return {
    ...report,state:positive ? "STRONG" : negative ? "WEAK" : "MIXED",
    label:positive ? "Positive alignment" : negative ? "Defensive alignment" : "Mixed / selective",
    advance_share:breadth!.advances/active,sector_advance_share:sectorUp/sectors.length,
    breadth_direction:breadth!.advances > breadth!.declines ? "ADVANCING" : breadth!.declines > breadth!.advances ? "DECLINING" : "BALANCED",
    nifty_direction:input.nifty.change_pct! > 0 ? "UP" : input.nifty.change_pct! < 0 ? "DOWN" : "FLAT",
    sector_direction:sectorUp > sectors.length/2 ? "ADVANCING" : sectorDown > sectors.length/2 ? "DECLINING" : "MIXED",
    volatility:currentMoodQuote(input.vix,session,now) && aligned(input.vix) ? input.vix.change_pct!>0 ? "RISING" : input.vix.change_pct!<0 ? "EASING" : "UNCHANGED" : null,
    evidence:[`${breadth!.advances} advancing / ${breadth!.declines} declining / ${breadth!.unchanged} unchanged in ${breadth!.covered} covered stocks.`,
      `Nifty ${input.nifty.change_pct! > 0 ? "up" : input.nifty.change_pct! < 0 ? "down" : "flat"} ${Math.abs(input.nifty.change_pct!).toFixed(2)}% versus its provider previous close.`,
      `${sectorUp} of ${sectors.length} covered sector indices advancing; ${sectorDown} declining.`,
      `Coverage ${breadth!.covered}/${breadth!.universe} stored-universe stocks; missing quotes are not unchanged.`],
    valid_until:new Date(expiry).toISOString(),
  };
}

/** Closing agreement uses actual dated closes; it never changes live eligibility. */
export function assessClosingMood(snapshot: (MoodSnapshotSource & {previous_session?:string}) | null): MarketMood {
  const report = assessMarketMood(null);
  report.label = "Closing evidence incomplete";
  report.methodology = MARKET_MOOD_METHOD.replace("Current-session", "Completed-session").replace("fresh sector", "same-date sector");
  const day = snapshot?.session_date;
  report.as_of = day || null;
  if (!snapshot?.usable || !day) return {...report, reason:"Completed-session prices are unavailable."};
  const counts = [snapshot.advances,snapshot.declines,snapshot.unchanged,snapshot.covered,snapshot.universe];
  if (!counts.every(v=>Number.isInteger(v) && v!>=0) || !snapshot.covered || !snapshot.universe
    || snapshot.covered>snapshot.universe || snapshot.advances!+snapshot.declines!+snapshot.unchanged! !== snapshot.covered)
    return {...report,reason:"Completed-session participation is incomplete."};
  const indices = snapshot.indices || [];
  const valid = (r:MoodQuote) => r.as_of?.slice(0,10)===day && finite(r.change_pct) && r.status==="EOD" && r.previous_session===snapshot.previous_session;
  const nifty = indices.find(r=>r.name==="Nifty 50" && valid(r));
  const supplied = indices.filter(r=>r.category==="Sector");
  const sectors = supplied.filter(valid);
  report.coverage={covered:snapshot.covered,universe:snapshot.universe,ratio:snapshot.covered/snapshot.universe,
    partial:snapshot.covered<snapshot.universe,sectors_covered:sectors.length,sectors_supplied:supplied.length};
  if (!nifty || snapshot.covered<30 || snapshot.covered/snapshot.universe<.5 || sectors.length<3 || sectors.length/supplied.length<.5)
    return {...report,reason:"Closing mood needs sufficient stock coverage and aligned Nifty/sector closes."};
  const up=snapshot.advances!, down=snapshot.declines!, active=up+down;
  if(active<30) return {...report,reason:"Too few moving stocks in the closing review."};
  const sectorUp=sectors.filter(r=>r.change_pct!>0).length, sectorDown=sectors.filter(r=>r.change_pct!<0).length;
  const positive=up>down && nifty.change_pct!>0 && sectorUp>sectors.length/2;
  const negative=down>up && nifty.change_pct!<0 && sectorDown>sectors.length/2;
  const vix=indices.find(r=>r.name==="India VIX" && valid(r));
  return {...report,state:positive?"STRONG":negative?"WEAK":"MIXED",label:positive?"Positive closing alignment":negative?"Defensive closing alignment":"Mixed / selective close",reason:null,
    advance_share:up/active,sector_advance_share:sectorUp/sectors.length,
    breadth_direction:up>down?"ADVANCING":down>up?"DECLINING":"BALANCED",
    nifty_direction:nifty.change_pct!>0?"UP":nifty.change_pct!<0?"DOWN":"FLAT",
    sector_direction:sectorUp>sectors.length/2?"ADVANCING":sectorDown>sectors.length/2?"DECLINING":"MIXED",
    volatility:vix?vix.change_pct!>0?"RISING":vix.change_pct!<0?"EASING":"UNCHANGED":null,
    evidence:[`${up} advancing / ${down} declining at the ${day} close.`,`${sectorUp} of ${sectors.length} aligned sector indices advanced.`, `Nifty closed ${nifty.change_pct!.toFixed(2)}% versus the previous completed session.`]};
}
