"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { buildMarketBrief } from "@/lib/home-summary";
import { apiFetch } from "@/lib/api";
import { formatDisplayDate } from "@/lib/date-format";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import s from "./TwinPulseHome.module.css";

type Quote = { name: string; price: number | null; change_pct: number | null; status: string; as_of?: string; unit?: string; provider?: string; reason?: string; contract?: string; series?: number[]; day_high?: number; day_low?: number; history_provider?: string; history_status?: string; history_as_of?: string; reference_check?: { status: string; date?: string; usdinr?: number; difference_pct?: number; scope: string } };
type Index = Quote & { series: number[] };
type Flow = { date: string; fii_buy: number; fii_sell: number; fii_net: number; dii_buy: number; dii_sell: number; dii_net: number };
type Context = { price?: { data_as_of?: string }; delivery?: { baseline_trend?: string; data_as_of?: string; obv?: { trend?: string } } };
type Stock = { symbol: string; close?: number; change_pct?: number; chg_pct?: number; sector?: string; obv_trend?: string; deliv_state?: string; context_as_of?: string; seasonality_return?: number; seasonality_years?: number; current_context?: Context; vs_nifty_pp?: number | null; gcd?: { state?: string; data_as_of?: string; start_date?: string } };
type Fo = { symbol: string; expiry: string; as_of: string; previous_session: string; price_change_pct: number | null; oi_change_pct: number | null; group: string; rollover_window: boolean; quote_as_of?: string; reason?: string };
type Overview = {
  price_as_of: string; fresh: boolean; summary: string; gaps: string[]; indices: Index[]; heatmap: Stock[];
  breadth: { advances: number; declines: number; unchanged: number; covered: number; universe: number; scope: string };
  fii_dii: Flow[]; fii_scope: string; flow_totals: Record<string, { sessions: number; fii_net: number; dii_net: number }>;
  fno: Fo[]; fno_basis: string; participation: { symbol: string; date: string; deliv_state: string; obv_trend: string }[];
  gcd: { as_of_date: string; ready_count: number; watching_count: number; processing_error_count: number } | null;
  gcd_candidates: { symbol: string; stage: string; days_to_window: number }[];
  seasonality: { months: number[]; scope: string; stocks: { symbol: string; months: { month: number; average: number; median: number; years: number; win_rate: number }[] }[] };
  scanner_matches: { symbol: string; scanner_id: string; as_of_date: string; previous_session: string }[];
  watchlist: { symbol: string; as_of_date: string | null; payload: { confirmation?: string; delivery?: string; obv?: string } | null }[];
  recent_alerts: { category: string; status: string; delivered_at: string | null }[];
  market: { market_date: string; payload: { primary_leaders: { index_name: string; outperformance_pct: number }[]; primary_laggards: { index_name: string; outperformance_pct: number }[] } } | null;
};
type Markets = { cache_status: string; refreshing: boolean; checked_at: string | null; global: Quote[]; india?: Quote[]; fno?: Fo[]; futures: Quote[]; commodities: Quote[]; issues: string[]; news?: { headlines: { title: string; url: string; published_at: string; source: string }[]; events: { title: string; starts_at: string; source: string; url?: string }[]; issues: string[]; scope: string } };
const n = (value: unknown) => value === null || value === undefined || !Number.isFinite(Number(value)) ? null : Number(value);
const num = (v: unknown, digits = 2) => n(v) === null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits });
const pct = (v: unknown) => n(v) === null ? "—" : `${Number(v) > 0 ? "+" : ""}${num(v)}%`;
const tone = (v: unknown) => n(v) === null || Number(v) === 0 ? s.neutral : Number(v) > 0 ? s.up : s.down;
const day = (v?: string | null) => v ? formatDisplayDate(v.slice(0, 10)) : "Unavailable";
const time = (v?: string | null) => v ? new Date(v).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" }) + " IST" : "Unavailable";
const month = (v: number) => new Date(2026, v - 1).toLocaleString("en", { month: "short" });
const profile = (symbol: string) => `/research/stock-profile/${encodeURIComponent(symbol)}`;
function Panel({ title, eyebrow, meta, children, href }: { title: string; eyebrow?: string; meta?: string; children: ReactNode; href?: string }) {
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  return <section className={`${s.panel} ${expanded ? s.expanded : ""}`} data-home-panel={title}>
    <header className={s.sectionHead}><div>{eyebrow && <p className={s.eyebrow}>{eyebrow}</p>}<h2>{title}</h2>{meta && <p className={s.meta}>{meta}</p>}</div></header>
    <div id={id} className={s.panelBody} tabIndex={0} role="region" aria-label={`${title} content`}>{children}</div>
    <div className={s.panelFoot}><button className={s.expandButton} aria-expanded={expanded} aria-controls={id} onClick={() => setExpanded(v => !v)}>{expanded ? "Collapse section ↑" : "Expand section ↓"}</button>{href && <Link className={s.textLink} href={href}>Open workspace ↗</Link>}</div>
  </section>;
}
function Spark({ values, label }: { values?: number[]; label: string }) {
  if (!values || values.length < 2) return null;
  const low = Math.min(...values), span = Math.max(...values) - low || 1;
  return <svg className={`${s.spark} ${tone(values[values.length - 1] - values[0])}`} viewBox="0 0 240 50" role="img" aria-label={`${label}: ${values.length} daily closes, first ${num(values[0])}, last ${num(values.at(-1))}`}><polyline fill="none" stroke="currentColor" strokeWidth="2" points={values.map((v, i) => `${i / (values.length - 1) * 238 + 1},${46 - (v - low) / span * 42}`).join(" ")} /></svg>;
}
function QuoteCard({ row }: { row: Quote }) {
  return <article className={s.quote}><div className={s.quoteName}>{row.name}</div><div className={s.quoteValue}><strong className={s.quotePrice}>{num(row.price)}</strong><span className={tone(row.change_pct)}>{pct(row.change_pct)}</span></div><Spark values={row.series} label={`${row.name} · ${row.history_provider || row.provider}`} />{!row.series?.length && row.day_low !== undefined && row.day_high !== undefined && <p className={s.range}>Day range {num(row.day_low)} – {num(row.day_high)}</p>}<div className={s.unit}>{row.unit || "Index points"} <span className={s.badge}>{row.status.replaceAll("_", " ")}</span></div><p className={s.quoteTime}>{time(row.as_of)}</p>{row.status === "UNAVAILABLE" && <p className={s.caution}>{row.reason}</p>}<details className={s.source}><summary>Source & chart details</summary><p>{row.provider || "Source unavailable"} · {row.contract || "Provider index / spot series"}</p><p>{row.reason || "Official completed daily closes; no live tick claim."}</p><p>Chart: {row.history_provider || (row.series?.length ? row.provider : "Daily history not supplied for this instrument; quote remains available")} {row.history_as_of ? `· ${day(row.history_as_of)}` : ""}</p>{row.history_status && <p>{row.history_status}</p>}{row.reference_check && <><p>ECB daily reference {num(row.reference_check.usdinr)} · {day(row.reference_check.date)} · Difference {pct(row.reference_check.difference_pct)}</p><p>{row.reference_check.status} · {row.reference_check.scope}</p></>}</details></article>;
}
const FO_GROUPS = ["LONG_BUILDUP", "SHORT_BUILDUP", "SHORT_COVERING", "LONG_UNWINDING", "MIXED", "NO_MATERIAL_CHANGE", "UNAVAILABLE"];

export function TwinPulseHome() {
  const [data, setData] = useState<Overview | null>(null), [markets, setMarkets] = useState<Markets | null>(null);
  const [error, setError] = useState(""), [marketError, setMarketError] = useState("");
  const [foGroup, setFoGroup] = useState("LONG_BUILDUP");
  const [foMode, setFoMode] = useState("completed");
  const [index, setIndex] = useState<Index | null>(null), [members, setMembers] = useState<Stock[]>([]), [memberState, setMemberState] = useState("");
  const memberController = useRef<AbortController | null>(null);
  const drillRef = useRef<HTMLDivElement | null>(null);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    const overview = () => apiFetch<Overview>("/api/home/overview", { signal: c.signal }).then(v => { setData(v); setError(""); }).catch(() => { if (!c.signal.aborted) setError("Master data could not be read. Check Data Health or retry."); });
    const sources = () => apiFetch<Markets>("/api/home/markets", { signal: c.signal }).then(v => { setMarkets(v); setMarketError(""); }).catch(() => { if (!c.signal.aborted) setMarketError("External feed unavailable. Last displayed snapshot is not current."); });
    void overview(); void sources();
    const a = setInterval(() => { if (!document.hidden) void sources(); }, 15000);
    const b = setInterval(() => { if (!document.hidden) void overview(); }, 180000);
    return () => { c.abort(); clearInterval(a); clearInterval(b); };
  }, [revision]);
  useEffect(() => () => memberController.current?.abort(), []);
  useEffect(() => { if (index) drillRef.current?.scrollIntoView({block:"nearest"}); }, [index, members]);
  async function openIndex(row: Index) {
    memberController.current?.abort(); const c = new AbortController(); memberController.current = c;
    setIndex(row); setMembers([]); setMemberState("Reading members and dated confirmations…");
    try {
      const result = await apiFetch<{ stocks: Stock[] }>(`/api/home/index-members?index_name=${encodeURIComponent(row.name)}`, { signal: c.signal });
      if (!c.signal.aborted) { setMembers(result.stocks || []); setMemberState(result.stocks?.length ? "" : "No locally mapped members are available for this index."); }
    } catch { if (!c.signal.aborted) setMemberState("Members could not be read. Select this index to retry."); }
  }
  const primary = ["Nifty 50", "Nifty Bank", "Nifty Midcap 100", "Nifty Smallcap 250", "India VIX"];
  const indices = data?.indices || [];
  const india = primary.map(name => markets?.india?.find(r => r.name === name && r.price !== null) || indices.find(r => r.name === name)).filter((r): r is Index => !!r);
  const breadth = data?.breadth;
  const bullish = breadth && breadth.advances > breadth.declines;
  const flow = data?.fii_dii[0];
  const brief = buildMarketBrief(data, marketError ? null : markets);
  const foRows = foMode === "quotes" ? markets?.fno || [] : data?.fno || [];
  const selectedFo = foRows.filter(r => r.group === foGroup);
  const sortedMembers = [...members].sort((a, b) => ((a.chg_pct ?? 0) - (b.chg_pct ?? 0)) * ((index?.change_pct ?? 0) < 0 ? 1 : -1));
  return <div className={s.home}>
    <header className={s.homeHead}><div><p className={s.eyebrow}>JOVADO / Home</p><h1>Market overview</h1><p className={s.meta}>India & global markets · Dated evidence, one place.</p></div><div className={s.search}><SymbolSearch showLabel /><button className={s.button} onClick={() => setRevision(v => v + 1)}>Check data</button></div></header>
    {error && <p role="alert" className={s.warning}>{error}</p>}
    {!data && !error && <p className={s.loading} role="status">Reading the shared JOVADO master…</p>}
    {brief.length > 0 && <section className={s.brief} aria-label="Market summary"><div className={s.briefLabel}>MARKET BRIEF {data?.price_as_of && <span className={s.meta}>· Cash as of {day(data.price_as_of)} · Global/commodity dates on cards</span>}</div><p>{brief.join(" ")}</p><details className={s.source}><summary>Observation dates & coverage</summary><p>Cash {day(data?.price_as_of)} · Global/commodity dates are shown on their cards. Different sessions are not one synchronised signal. {markets?.refreshing ? "Feed refresh in progress." : ""}</p><p>Missing/stale feeds are excluded from this brief. No automatic trade instruction.</p></details></section>}
    <div className={s.twins}><Panel eyebrow="01 / India pulse" title={data ? bullish ? "Broader participation is positive" : "Broader participation is weak" : "India pulse"} meta={`Completed master ${day(data?.price_as_of)} · ${data?.fresh ? "Aligned with expected session" : "Freshness not confirmed"}`}>
      <div className={s.breadthNumbers}><strong className={s.up}>{breadth?.advances ?? "—"}<small>Advances</small></strong><strong className={s.down}>{breadth?.declines ?? "—"}<small>Declines</small></strong><strong>{breadth?.unchanged ?? "—"}<small>Unchanged</small></strong></div>
      {breadth && <><div className={s.breadthBar} role="img" aria-label={`${breadth.advances} advancing, ${breadth.declines} declining, ${breadth.unchanged} unchanged`}><span style={{ width: `${breadth.advances / (breadth.covered || 1) * 100}%`, background: "var(--color-positive)" }} /><span style={{ width: `${breadth.declines / (breadth.covered || 1) * 100}%`, background: "var(--color-negative)" }} /></div><p className={s.meta}>{breadth.covered}/{breadth.universe} comparable stored stocks. Not exchange-wide live breadth.</p></>}
      <div className={s.miniGrid}>{india.map(r => <div key={r.name} className={s.mini}><span>{r.name}</span><strong>{num(r.price)}</strong><b className={tone(r.change_pct)}>{pct(r.change_pct)}</b><small>{r.status} · {day(r.as_of)}</small></div>)}</div>
    </Panel><Panel eyebrow="02 / Global pulse" title="Global futures & sentiment" meta="Source-labelled snapshots · Trading breaks and weekend closures apply">
      {(marketError || markets?.cache_status === "STALE") && <p role="status" className={s.warning}>{marketError || "Cached feed is old; do not treat it as current."}</p>}
      {!markets?.futures.length && <p role="status">{!markets || markets.refreshing || markets.cache_status === "WARMING" ? "Fetching global feeds. This may take a minute…" : "Global futures unavailable; check provider status below."}</p>}
      <div className={s.quoteGrid}>{markets?.futures.map(r => <QuoteCard row={r} key={r.name} />)}</div>
      <p className={s.meta}>Rolling series, not a dated exchange contract. Yahoo fallback is delayed/unverified, never labelled LIVE.</p>
    </Panel></div>
    <Panel title="World market ribbon" meta="Cash indices and provider global indicators are separate from the futures above"><div className={s.worldGrid}>{markets?.global.map(r => <QuoteCard row={r} key={r.name} />)}</div>{!markets?.global.length && <p role="status">{!markets || markets.refreshing || markets.cache_status === "WARMING" ? "Loading global quote snapshots…" : "Global quotes could not be read. See provider status in Data trust below."}</p>}</Panel>
    <Panel title="Commodities & currencies" eyebrow="Cross-market context" meta="MCX rates are futures quotes — not retail bullion rates. Units and contract shown on every card."><div className={s.commodityGrid}>{markets?.commodities.map(r => <QuoteCard row={r} key={r.name} />)}</div></Panel>
    <div className={s.atlas}><Panel title="Indices heatmap" eyebrow="Market atlas" meta={`Official closes through ${day(data?.price_as_of)} · Tap an index to inspect leaders or draggers`} href="/indices">
      <div className={s.indexGrid}>{indices.map(r => <button key={r.name} className={`${s.heatTile} ${tone(r.change_pct)}`} aria-pressed={index?.name === r.name} onClick={() => void openIndex(r)}><span>{r.name}</span><strong>{pct(r.change_pct)}</strong><small>{day(r.as_of)} · {r.status}</small></button>)}</div>
      <p className={s.meta}>+ positive / − negative daily move. Every tile uses its own date; stale tiles are marked.</p>
      {index && <div className={s.drill} ref={drillRef}>
        <div className={s.sectionHead}><h3>{index.name}: {(index.change_pct ?? 0) < 0 ? "dragging" : "leading"} stocks</h3><button className={s.button} onClick={() => { memberController.current?.abort(); setIndex(null); }}>Close details</button></div>
        <p className={s.meta}>Price ranking, not weighted index contribution. Flow and GCD dates are separate; missing confirmation is not a pass.</p>
        {memberState && <p role="status">{memberState}</p>}
        <div className={s.memberGrid}>{sortedMembers.slice(0, 12).map(r => {
          const delivery = r.current_context?.delivery?.baseline_trend || "Unavailable";
          const obv = r.current_context?.delivery?.obv?.trend || r.obv_trend || "Unavailable";
          const confirmedFlow = delivery.toUpperCase() === "RISING" && obv.toUpperCase() === "RISING";
          return <Link href={profile(r.symbol)} className={s.member} key={r.symbol}>
            <strong>{r.symbol} <span className={tone(r.chg_pct)}>{pct(r.chg_pct)}</span></strong>
            <span className={confirmedFlow ? s.up : undefined}>Delivery {delivery} · OBV {obv}{confirmedFlow ? " · Both rising" : ""}</span>
            <span className={tone(r.vs_nifty_pp)}>vs Nifty {n(r.vs_nifty_pp) === null ? "Unavailable" : `${num(r.vs_nifty_pp)}pp`}</span>
            <small>Flow {day(r.current_context?.price?.data_as_of)} · Seasonality <b className={tone(r.seasonality_return)}>{pct(r.seasonality_return)}</b> / {r.seasonality_years ?? "—"}Y</small>
            <small>GCD {r.gcd?.state || "Unavailable"} · batch {day(r.gcd?.data_as_of)}</small>
          </Link>;
        })}</div><Link className={s.textLink} href="/indices">Full member coverage in Indices ↗</Link>
      </div>}
    </Panel><Panel title="Sector rotation" meta={`20-session relative performance vs Nifty · ${day(data?.market?.market_date)}`} href="/heatmaps">
      {([['Leading Nifty', 'primary_leaders'], ['Weak vs Nifty', 'primary_laggards']] as const).map(([title, key]) => <div className={s.rotation} key={key}><h3>{title}</h3>{data?.market?.payload[key]?.slice(0, 4).map(r => <div key={r.index_name}><span>{r.index_name}</span><strong className={tone(r.outperformance_pct)}>{num(r.outperformance_pct)}pp</strong><div className={s.rankBar} style={{ width: `${Math.min(100, Math.abs(Number(r.outperformance_pct)) * 6)}%`, background: Number(r.outperformance_pct) >= 0 ? "var(--color-positive)" : "var(--color-negative)" }} /></div>)}</div>)}{!data?.market && <p>Completed sector report unavailable.</p>}
    </Panel></div>
    <Panel title="Stock market heatmap" meta={`36 highest current-session-turnover stored stocks · ${day(data?.price_as_of)} · Tiles open stock research`} href="/heatmaps"><div className={s.stockGrid}>{data?.heatmap.map(r => <Link className={`${s.heatTile} ${tone(r.change_pct)}`} href={profile(r.symbol)} key={r.symbol}><span>{r.symbol}</span><strong>{pct(r.change_pct)}</strong><small>₹{num(r.close)}</small></Link>)}</div></Panel>
    <Panel title="F&O positioning map" eyebrow="Price × open interest" meta={data?.fno_basis} href="/research/market-maps">
      <div className={s.search}><button className={s.button} aria-pressed={foMode === "completed"} onClick={() => setFoMode("completed")}>Completed sessions</button><button className={s.button} aria-pressed={foMode === "quotes"} onClick={() => setFoMode("quotes")}>Upstox quote snapshots</button></div>
      <p className={s.meta}>{foMode === "completed" ? "Official stored session comparison" : "Provider price/OI snapshots versus a matching prior-session contract baseline; inspect each timestamp. Not tick-synchronised or a guaranteed live feed."}</p>
      <div className={s.foTabs}>{FO_GROUPS.map(g => <button key={g} aria-pressed={foGroup === g} className={s.foTab} onClick={() => setFoGroup(g)}>{g.replaceAll("_", " ")}<strong>{foRows.filter(r => r.group === g).length}</strong></button>)}</div><div className={s.memberGrid}>{selectedFo.slice(0, 18).map(r => <Link key={r.symbol} className={s.member} href={profile(r.symbol)}><strong>{r.symbol}</strong><span>Price {pct(r.price_change_pct)} · OI {pct(r.oi_change_pct)}</span><small>{day(r.as_of)} vs {day(r.previous_session)} · Expiry {day(r.expiry)}</small>{r.quote_as_of && <small>Last trade {time(r.quote_as_of)}</small>}{r.group === "UNAVAILABLE" && <small>{r.reason}</small>}{r.rollover_window && <small className={s.caution}>Near expiry: rollover can distort OI</small>}</Link>)}</div><p className={s.meta}>{selectedFo.length} in this group · First 18 shown · {foRows.length} source-covered contracts. Options are not mixed in.</p>
    </Panel>
    <div className={s.twins}><Panel title="Institutional cash flow" eyebrow="FII / DII" meta={`₹ crore · Report ${day(flow?.date)} · Not live institutional orders`}>
      {flow ? <><div className={s.flowCards}>{([['FII', 'fii'], ['DII', 'dii']] as const).map(([label, key]) => <div key={key}><h3>{label}</h3><strong className={tone(flow[`${key}_net`])}>{num(flow[`${key}_net`])}</strong><small>Buy {num(flow[`${key}_buy`])} · Sell {num(flow[`${key}_sell`])}</small></div>)}</div><div className={s.flowChart} role="img" aria-label="Last 20 reports: paired FII and DII net flows, positive above zero and negative below"><div className={s.zeroLine} />{[...data!.fii_dii.slice(0, 20)].reverse().map(r => { const max = Math.max(...data!.fii_dii.slice(0, 20).flatMap(v => [Math.abs(Number(v.fii_net)), Math.abs(Number(v.dii_net))]), 1); return <div className={s.flowPair} key={r.date} title={`${day(r.date)}: FII ${num(r.fii_net)}, DII ${num(r.dii_net)} crore`}>{[r.fii_net, r.dii_net].map((v, i) => <span key={i} style={{ height: `${Math.abs(Number(v)) / max * 46}%`, top: Number(v) >= 0 ? `${50 - Math.abs(Number(v)) / max * 46}%` : "50%", background: i === 0 ? "var(--color-info)" : "var(--color-positive)" }} />)}</div>; })}</div><p className={s.meta}>Blue: FII · Teal: DII · Above/below centre = net buy/sell · 20 reported sessions</p><div className={s.miniGrid}>{Object.entries(data!.flow_totals).map(([label, r]) => <div className={s.mini} key={label}><b>{label} · {r.sessions} sessions</b><span>FII <em className={tone(r.fii_net)}>{num(r.fii_net)}</em></span><span>DII <em className={tone(r.dii_net)}>{num(r.dii_net)}</em></span></div>)}</div><details className={s.source}><summary>Exact daily values & provenance</summary><p>{data!.fii_scope}</p>{data!.fii_dii.slice(0, 20).map(r => <p key={r.date}>{day(r.date)} · FII {num(r.fii_net)} · DII {num(r.dii_net)} Cr</p>)}</details></> : <p>Verified cash flow report unavailable.</p>}
    </Panel><Panel title="News & upcoming macro events" meta="Official sources only · Not complete breaking-news coverage">
      {markets?.news?.headlines?.slice(0, 6).map((r, i) => <a className={s.news} key={i} href={r.url} target="_blank" rel="noopener noreferrer"><small>{r.source} · {time(r.published_at)}</small><strong>{r.title} ↗</strong></a>)}
      <h3 className={s.subhead}>Next 14 days</h3>{markets?.news?.events?.slice(0, 5).map((r, i) => <p className={s.event} key={i}><strong>{r.title}</strong><span>{time(r.starts_at)} · {r.source}</span></p>)}{!markets?.news?.events?.length && <p className={s.meta}>Calendar feed unavailable or no verified upcoming events. This does not mean there are no market-moving events.</p>}{markets?.news?.issues?.map(r => <p className={s.caution} key={r}>{r}</p>)}<p className={s.meta}>No guessed forecasts, surprise scores or geopolitical-impact predictions.</p>
    </Panel></div>
    <div className={s.twins}><Panel title="Seasonality continuity" meta={data?.seasonality.scope} href="/research/seasonality"><div className={s.seasonGrid}><b>Stock</b>{data?.seasonality.months.map(m => <b key={m}>{month(m)}</b>)}{data?.seasonality.stocks.map(r => <div className={s.seasonRow} key={r.symbol}><Link href={profile(r.symbol)}>{r.symbol}</Link>{data.seasonality.months.map(m => { const v = r.months.find(v => v.month === m); return <div key={m} className={`${s.seasonCell} ${tone(v?.average)}`}><strong>{pct(v?.average)}</strong><small>{v ? `${num(v.win_rate, 0)}% win · ${v.years}Y` : "No history"}</small></div>; })}</div>)}</div><p className={s.meta}>Completed historical months only, not a forecast. No claim that every symbol has equal history.</p></Panel><Panel title="GCD • next 14 days" meta={`Completed batch ${day(data?.gcd?.as_of_date)} · ${data?.gcd?.processing_error_count ?? "—"} processing errors`} href="/scan"><div className={s.timeline}>{data?.gcd_candidates.map((r, i) => <Link key={`${r.symbol}-${i}`} href={profile(r.symbol)}><strong>{r.symbol}</strong><span>{r.days_to_window === 0 ? "Active / starts now" : `In ${r.days_to_window} days`}</span><small>{r.stage.replaceAll("_", " ")}</small></Link>)}</div>{!data?.gcd_candidates.length && <p>No stored candidates in this window.</p>}<p className={s.meta}>First 12 ranked windows, not all cycles. Historical cycle evidence is separate from present confirmation.</p></Panel></div>
    <Panel title="Delivery & OBV evidence" meta={`Completed context ${day(data?.price_as_of)} · First 24 of up to 250 alphabetical scanner-context rows, not a ranked buy list`} href="/heatmaps"><div className={s.memberGrid}>{data?.participation.slice(0, 24).map(r => <Link href={profile(r.symbol)} key={r.symbol} className={s.member}><strong>{r.symbol}</strong><span>Delivery {r.deliv_state || "Unavailable"} · OBV {r.obv_trend || "Unavailable"}</span><small>{day(r.date)}</small></Link>)}</div>{!data?.participation.length && <p>Matching-date scanner context is not ready.</p>}</Panel>
    <Panel title="New scanner matches" meta="New versus the previous completed run · First 24 across Daily Breakout and VCP · No Home-only liquidity gate" href="/scan"><div className={s.memberGrid}>{data?.scanner_matches.map(r => <Link href={profile(r.symbol)} key={`${r.scanner_id}-${r.symbol}`} className={s.member}><strong>{r.symbol}</strong><span>{r.scanner_id === "native_03_vcp_daily" ? "VCP Daily" : "Daily Breakout"}</span><small>{day(r.as_of_date)} vs {day(r.previous_session)}</small></Link>)}</div>{!data?.scanner_matches.length && <p>No verified new matches, or a comparison run is unavailable.</p>}</Panel>
    <Panel title="My watchlist" meta="Saved completed-day observations · First 20 symbols · Private portfolio values stay in Portfolio Overview" href="/watchlist"><div className={s.memberGrid}>{data?.watchlist.map(r => <Link href={profile(r.symbol)} key={r.symbol} className={s.member}><strong>{r.symbol}</strong><span>{r.payload?.confirmation || "No saved observation"}</span><small>{day(r.as_of_date)} · Delivery {r.payload?.delivery || "Unavailable"} · OBV {r.payload?.obv || "Unavailable"}</small></Link>)}</div></Panel>
    <footer className={s.panel}><div className={s.sectionHead}><div><h2>Data trust & alert evidence</h2><p className={s.meta}>No page visit sends a Telegram message or starts a scan.</p></div><Link className={s.textLink} href="/data-health">Data Health ↗</Link><Link className={s.textLink} href="/alerts">Alert Control ↗</Link></div><details className={s.source}><summary>Coverage, source gaps and latest delivery records</summary>{[...(data?.gaps || []), ...(markets?.issues || [])].map(r => <p key={r}>{r}</p>)}{data?.recent_alerts.map((r, i) => <p key={i}>{r.category} · {r.status} · {time(r.delivered_at)}</p>)}</details><p className={s.meta}>Research context only. Relative strength, historical returns and OI classifications are not automatic trade calls.</p></footer>
  </div>;
}
