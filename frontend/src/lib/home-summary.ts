type Observation = { name: string; price: number | null; change_pct: number | null; status: string; as_of?: string };
type OverviewInput = { price_as_of: string; breadth: { advances: number; declines: number; covered: number }; fii_dii: { date: string; fii_net: number; dii_net: number }[] };
type MarketsInput = { cache_status: string; futures: Observation[]; commodities: Observation[] };
const finite = (v: unknown): v is number => v !== null && v !== undefined && Number.isFinite(Number(v));
const pct = (v: number) => `${v > 0 ? "+" : ""}${Number(v).toFixed(2)}%`;
function valid(r: Observation) { return finite(r.price) && finite(r.change_pct) && !["STALE", "UNAVAILABLE"].includes(r.status); }

/** Observed moves, never a count-of-positive proxy for a market forecast. */
export function buildMarketBrief(data: OverviewInput | null, markets: MarketsInput | null): string[] {
  const parts: string[] = [];
  if (data?.breadth.covered) {
    const { advances, declines } = data.breadth;
    parts.push(advances === declines ? "Indian cash-market breadth was balanced in the last completed session." : `${declines > advances ? "Declines" : "Advances"} led Indian cash-market breadth (${advances.toLocaleString("en-IN")} up / ${declines.toLocaleString("en-IN")} down).`);
  }
  if (markets && markets.cache_status === "READY") {
    const futures = markets.futures.filter(valid);
    // Never compare different trading dates under one 'global mood' label.
    const dates = new Set(futures.map(r => r.as_of?.slice(0,10)).filter(Boolean));
    if (futures.length >= 2 && dates.size === 1) {
      const direction = futures.every(r => Number(r.change_pct) < 0) ? "lower" : futures.every(r => Number(r.change_pct) > 0) ? "higher" : "mixed";
      const names: Record<string,string> = {"S&P 500 futures":"S&P","Nasdaq 100 futures":"Nasdaq","Dow futures":"Dow","Russell 2000 futures":"Russell"};
      parts.push(`US futures snapshots were ${direction}: ${futures.slice(0,3).map(r => `${names[r.name] || r.name} ${pct(Number(r.change_pct))}`).join(", ")}.`);
    }
    const commodities = markets.commodities.filter(valid);
    const selected = ["WTI futures","Brent futures","Gold futures","USDINR"].map(name => commodities.find(r=>r.name===name)).filter((r):r is Observation=>!!r && Math.abs(Number(r.change_pct))>=.1);
    if (selected.length) parts.push(selected.slice(0,3).map(r=>`${r.name.replace(" futures","")} ${pct(Number(r.change_pct))}`).join(" · ")+".");
  }
  const flow = data?.fii_dii[0];
  // Do not add a stale report to current cash-session commentary.
  if (flow && flow.date === data?.price_as_of && finite(flow.fii_net) && finite(flow.dii_net)) {
    const describe = (name:string, value:number) => `${name} ${Number(value) > 0 ? "bought net" : Number(value) < 0 ? "sold net" : "net flow was"} ₹${Math.abs(Number(value)).toLocaleString("en-IN",{maximumFractionDigits:2})} Cr`;
    parts.push(`${describe("FII",flow.fii_net)}; ${describe("DII",flow.dii_net)} in cash.`);
  }
  return parts;
}
