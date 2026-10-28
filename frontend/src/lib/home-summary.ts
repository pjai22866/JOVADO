import type { LiveMoodInput, MarketMood, MoodQuote } from "./home-mood";

type Observation = { name: string; price: number | null; change_pct: number | null; status: string; as_of?: string; health?: { colour: string; code: string } };
type OverviewInput = { price_as_of: string; breadth: { advances: number; declines: number; covered: number }; fii_dii: { date: string; fii_net: number; dii_net: number }[]; market?: { market_date:string; payload: { primary_leaders: {index_name:string;outperformance_pct:number}[]; primary_laggards: {index_name:string;outperformance_pct:number}[] } } | null };
type MarketsInput = { cache_status: string; futures: Observation[]; commodities: Observation[]; india?: Observation[]; volatility?: Observation[] };
const finite = (v: unknown): v is number => v !== null && v !== undefined && Number.isFinite(Number(v));
const pct = (v: number) => `${v > 0 ? "+" : ""}${Number(v).toFixed(2)}%`;
function valid(r: Observation) { return finite(r.price) && finite(r.change_pct) && !["STALE", "UNAVAILABLE"].includes(r.status) && r.health?.colour !== "RED" && !["STALE","REVIEW"].includes(r.health?.code || ""); }

/** @deprecated Completed-session summary retained for compatibility; Live Home uses buildLiveMarketBrief. */
export function buildMarketBrief(data: OverviewInput | null, markets: MarketsInput | null, snapshot: {advances:number;declines:number;covered:number;session_date?:string;as_of?:string} | null = null): string[] {
  const parts: string[] = [];
  if (snapshot?.covered) {
    const {advances,declines}=snapshot;
    parts.push(`Current-session stock snapshots (${snapshot.session_date}): ${advances.toLocaleString("en-IN")} advancing / ${declines.toLocaleString("en-IN")} declining among ${snapshot.covered.toLocaleString("en-IN")} covered stocks; not exchange-wide breadth.`);
  } else if (data?.breadth.covered) {
    const { advances, declines } = data.breadth;
    parts.push(advances === declines ? `Completed cash breadth (${data.price_as_of}) was balanced.` : `${declines > advances ? "Declines" : "Advances"} led completed cash breadth (${data.price_as_of}: ${advances.toLocaleString("en-IN")} up / ${declines.toLocaleString("en-IN")} down).`);
  }
  if (markets && markets.cache_status === "READY") {
    const vix = markets.india?.find(r=>r.name==="India VIX" && valid(r) && r.as_of?.slice(0,10)===(snapshot?.session_date || data?.price_as_of));
    if (vix) parts.push(`India VIX ${Number(vix.price).toFixed(2)}, ${Number(vix.change_pct)>0 ? "up" : Number(vix.change_pct)<0 ? "down" : "unchanged"} ${pct(Number(vix.change_pct))}: ${Number(vix.change_pct)>0 ? "expected volatility rose" : Number(vix.change_pct)<0 ? "expected volatility eased" : "expected volatility was unchanged"}, not a directional signal.`);
    const futures = markets.futures.filter(valid);
    // Never compare different trading dates under one 'global mood' label.
    const dates = new Set(futures.map(r => r.as_of?.slice(0,10)).filter(Boolean));
    if (futures.length >= 2 && dates.size === 1) {
      const direction = futures.every(r => Number(r.change_pct) < 0) ? "lower" : futures.every(r => Number(r.change_pct) > 0) ? "higher" : "mixed";
      const names: Record<string,string> = {"S&P 500 futures":"S&P","Nasdaq 100 futures":"Nasdaq","Dow futures":"Dow","Russell 2000 futures":"Russell"};
      parts.push(`US futures snapshots were ${direction} (${[...dates][0]}): ${futures.slice(0,3).map(r => `${names[r.name] || r.name} ${pct(Number(r.change_pct))}`).join(", ")}.`);
    }
    const commodities = markets.commodities.filter(valid);
    const selected = ["WTI futures","Brent futures","Gold futures","USDINR"].map(name => commodities.find(r=>r.name===name)).filter((r):r is Observation=>!!r && Math.abs(Number(r.change_pct))>=.1);
    if (selected.length) parts.push(selected.slice(0,3).map(r=>`${r.name.replace(" futures","")} ${pct(Number(r.change_pct))}`).join(" · ")+".");
  }
  const report = data?.market;
  if (report && report.market_date===data?.price_as_of) {
    const leader=report.payload.primary_leaders.find(r=>finite(r.outperformance_pct) && Number(r.outperformance_pct)>0);
    const laggard=report.payload.primary_laggards.find(r=>finite(r.outperformance_pct) && Number(r.outperformance_pct)<0);
    if(leader || laggard) parts.push(`Over 20 completed sessions vs Nifty: ${[leader ? `${leader.index_name} led by ${Number(leader.outperformance_pct).toFixed(2)}pp` : "",laggard ? `${laggard.index_name} lagged by ${Math.abs(Number(laggard.outperformance_pct)).toFixed(2)}pp` : ""].filter(Boolean).join("; ")} (through ${report.market_date}).`);
  }
  const flow = data?.fii_dii[0];
  // Do not add a stale report to current cash-session commentary.
  if (flow && flow.date === data?.price_as_of && finite(flow.fii_net) && finite(flow.dii_net)) {
    const describe = (name:string, value:number) => `${name} ${Number(value) > 0 ? "bought net" : Number(value) < 0 ? "sold net" : "net flow was"} ₹${Math.abs(Number(value)).toLocaleString("en-IN",{maximumFractionDigits:2})} Cr`;
    parts.push(`${describe("FII",flow.fii_net)}; ${describe("DII",flow.dii_net)} in cash (${flow.date}).`);
  }
  return parts;
}

type BriefMarkets = { cache_status:string; futures?:MoodQuote[]; commodities?:MoodQuote[] };
const sessionDay = (stamp:number) => new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).format(stamp);

function currentExternal(row:MoodQuote, now:number):boolean {
  const stamp=Date.parse(row.as_of || "");
  return finite(row.price) && Number(row.price)>0 && finite(row.change_pct)
    && ["SNAPSHOT","DELAYED_SNAPSHOT"].includes(row.status)
    && row.health?.colour!=="RED" && !["STALE","REVIEW"].includes(row.health?.code || "")
    && Number.isFinite(stamp) && stamp<=now && now-stamp<=900000 && sessionDay(stamp)===sessionDay(now);
}

function freshSector(row:MoodQuote, session:string, now:number):boolean {
  const stamp=Date.parse(row.as_of || "");
  return row.status==="SNAPSHOT" && row.health?.colour==="GREEN" && !["STALE","REVIEW"].includes(row.health.code || "")
    && finite(row.change_pct) && Number.isFinite(stamp) && stamp<=now && now-stamp<=300000 && sessionDay(stamp)===session;
}

/** Plain-language current observations; no numeric ticker list or EOD fallback. */
export function buildLiveMarketBrief(mood:MarketMood, live:LiveMoodInput | null, markets:BriefMarkets | null = null, now=Date.now()):string[] {
  const expires=Date.parse(mood.valid_until || "");
  if (mood.state==="UNKNOWN" || !live || !live.usable || live.cache_status!=="READY" || !live.is_market_open
    || live.session_date!==sessionDay(now) || !Number.isFinite(expires) || expires<now) return [];
  const parts:string[]=[];
  if (mood.state==="STRONG") parts.push("Advancing stocks, Nifty and most covered sector indices are aligned positively; participation is constructive within the covered universe.");
  else if (mood.state==="WEAK") parts.push("Declining stocks, Nifty and most covered sector indices are aligned defensively; weakness is spread across the covered universe.");
  else if (mood.breadth_direction==="DECLINING" && mood.nifty_direction==="UP") parts.push("Nifty is firmer while more covered stocks are declining; the advance is concentrated rather than broad-based.");
  else if (mood.breadth_direction==="ADVANCING" && mood.nifty_direction==="DOWN") parts.push("More covered stocks are advancing while Nifty is weaker; participation is mixed rather than a broad market decline.");
  else parts.push("Current stock and index participation are mixed; leadership is selective rather than market-wide.");

  const sectors=(live.sectors || []).filter(row=>freshSector(row,live.session_date!,now));
  const nifty=live.nifty;
  if (nifty && freshSector(nifty,live.session_date!,now)) {
    const ranked=sectors.map(row=>({name:row.name.replace(/^Nifty\s+/i,""),relative:Number(row.change_pct)-Number(nifty.change_pct)}));
    const leaders=[...ranked].filter(row=>row.relative>0).sort((a,b)=>b.relative-a.relative).slice(0,2);
    const laggards=[...ranked].filter(row=>row.relative<0).sort((a,b)=>a.relative-b.relative).slice(0,2);
    if (leaders.length && laggards.length) parts.push(`Relative leadership sits with ${leaders.map(row=>row.name).join(" and ")}, while ${laggards.map(row=>row.name).join(" and ")} trail Nifty.`);
    else if (leaders.length) parts.push(`${leaders.map(row=>row.name).join(" and ")} lead the covered sector set relative to Nifty.`);
    else if (laggards.length) parts.push(`${laggards.map(row=>row.name).join(" and ")} are the weakest covered sectors relative to Nifty.`);
  }

  parts.push(...externalMarketBrief(markets,now));
  return parts.slice(0,3);
}

/** Global context has its own quote-age checks, independent of NSE session state. */
export function externalMarketBrief(markets:BriefMarkets | null, now=Date.now()):string[] {
  const context:string[]=[];
  if (markets?.cache_status==="READY") {
    const futures=(markets.futures || []).filter(row=>currentExternal(row,now));
    const dates=new Set(futures.map(row=>sessionDay(Date.parse(row.as_of!))));
    if (futures.length>=2 && dates.size===1) {
      const direction=futures.every(row=>Number(row.change_pct)>0) ? "firmer" : futures.every(row=>Number(row.change_pct)<0) ? "softer" : "mixed";
      const delayed=futures.some(row=>row.status==="DELAYED_SNAPSHOT" || row.health?.colour!=="GREEN");
      context.push(`${delayed ? "Delayed US futures" : "Current US futures snapshots"} are ${direction}`);
    }
    const oil=["WTI futures","Brent futures"].map(name=>(markets.commodities || []).find(row=>row.name===name && currentExternal(row,now)));
    if (oil.every((row):row is MoodQuote=>!!row) && oil.every(row=>Number(row.change_pct)>0)) context.push("both oil benchmarks are firmer in the available snapshots");
    else if (oil.every((row):row is MoodQuote=>!!row) && oil.every(row=>Number(row.change_pct)<0)) context.push("both oil benchmarks are softer in the available snapshots");
  }
  return context.length ? [`${context.join("; ")}; these are external context, not live confirmation of the Indian market mood.`] : [];
}
