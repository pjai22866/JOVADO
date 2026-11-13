"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { buildLiveMarketBrief, externalMarketBrief } from "@/lib/home-summary";
import { assessMarketMood, assessClosingMood, liveMoodInput } from "@/lib/home-mood";
import { feedHealth, type HomeQuote } from "@/lib/home-health";
import { usableBreadth } from "@/lib/home-breadth";
import { usableHomeLive, type HomeLive, type CurrentIndex, type CurrentStock, type FnoLive, type CurrentFuture } from "@/lib/home-live";
import { homeChanges } from "@/lib/home-changes";
import { HomeResearchFocus } from "./HomeResearchFocus";
import { HomeEvidenceDesk } from "./HomeEvidenceDesk";
import { HomeOptions, type OptionRow } from "./HomeOptions";
import { HomeTradingDesk, LiveWatchlist } from "./HomeTradingDesk";
import { HomeBreadthGauge } from "./HomeBreadthGauge";
import { apiFetch } from "@/lib/api";
import { FnoRestrictionsPanel } from "@/components/fno/FnoRestrictions";
import { formatDisplayDate } from "@/lib/date-format";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import s from "./TwinPulseHome.module.css";

type Quote = HomeQuote;
type Index = CurrentIndex;
type Flow = { date: string; fii_buy: number; fii_sell: number; fii_net: number; dii_buy: number; dii_sell: number; dii_net: number };
type Context = { price?: { data_as_of?: string }; delivery?: { baseline_trend?: string; data_as_of?: string; obv?: { trend?: string } } };
type Stock = { symbol: string; close?: number; change_pct?: number; chg_pct?: number; sector?: string; obv_trend?: string; deliv_state?: string; context_as_of?: string; seasonality_return?: number; seasonality_years?: number; current_context?: Context; vs_nifty_pp?: number | null; gcd?: { state?: string; data_as_of?: string; start_date?: string } };
type Fo = { symbol: string; expiry: string; as_of: string; previous_session: string; price_change_pct: number | null; oi_change_pct: number | null; group: string; rollover_window: boolean; quote_as_of?: string; reason?: string };
type Overview = {
  closing?: HomeLive; closing_options?: OptionRow[]; price_as_of: string; fresh: boolean; summary: string; gaps: string[]; indices: Index[]; heatmap: Stock[];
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
type Markets = { cache_status: string; refreshing: boolean; checked_at: string | null; global: Quote[]; india?: Quote[]; volatility?: Quote[]; fno?: Fo[]; futures: Quote[]; commodities: Quote[]; issues: string[]; news?: { india_events?: { checked_at?: string; rows: {symbol:string;title:string;date:string;kind:string;url:string;published_at?:string}[] }; headlines: { title: string; url: string; published_at: string; source: string }[]; events: { title: string; starts_at: string; ends_on?:string; time_precision?:string; source: string; url?: string }[]; checked_at?:string; issues: string[]; scope: string } };
const n = (value: unknown) => value === null || value === undefined || !Number.isFinite(Number(value)) ? null : Number(value);
const num = (v: unknown, digits = 2) => n(v) === null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits });
const pct = (v: unknown) => n(v) === null ? "—" : `${Number(v) > 0 ? "+" : ""}${num(v)}%`;
const tone = (v: unknown) => n(v) === null || Number(v) === 0 ? s.neutral : Number(v) > 0 ? s.up : s.down;
const day = (v?: string | null) => v ? formatDisplayDate(v.slice(0, 10)) : "Unavailable";
const time = (v?: string | null) => v?.length === 10 ? `Close ${day(v)}` : v ? new Date(v).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" }) + " IST" : "Unavailable";
const month = (v: number) => new Date(2026, v - 1).toLocaleString("en", { month: "short" });
const profile = (symbol: string) => `/research/stock-profile/${encodeURIComponent(symbol)}`;
const clockTime = (v?: string | null) => v ? new Date(v).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour12: false }) + " IST" : "Awaiting quote";
function Panel({ title, eyebrow, meta, children, href, ribbon = false }: { title: string; eyebrow?: string; meta?: string; children: ReactNode; href?: string; ribbon?: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  return <section className={`${s.panel} ${expanded ? s.expanded : ""} ${ribbon ? s.ribbonPanel : ""}`} data-home-panel={title}>
    <header className={s.sectionHead}><div>{eyebrow && <p className={s.eyebrow}>{eyebrow}</p>}<h2>{title}</h2>{meta && <p className={s.meta}>{meta}</p>}</div></header>
    <div id={id} className={s.panelBody} tabIndex={0} role="region" aria-label={`${title} content`}>{children}</div>
    {!ribbon && <div className={s.panelFoot}><button className={s.expandButton} aria-expanded={expanded} aria-controls={id} onClick={() => setExpanded(v => !v)}>{expanded ? "Collapse section ↑" : "Expand section ↓"}</button>{href && <Link className={s.textLink} href={href}>Open workspace ↗</Link>}</div>}
  </section>;
}
function Spark({ values, label }: { values?: number[]; label: string }) {
  if (!values || values.length < 2) return null;
  const low = Math.min(...values), span = Math.max(...values) - low || 1;
  return <svg className={`${s.spark} ${tone(values[values.length - 1] - values[0])}`} viewBox="0 0 240 50" role="img" aria-label={`${label}: ${values.length} daily closes, first ${num(values[0])}, last ${num(values.at(-1))}`}><polyline fill="none" stroke="currentColor" strokeWidth="2" points={values.map((v, i) => `${i / (values.length - 1) * 238 + 1},${46 - (v - low) / span * 42}`).join(" ")} /></svg>;
}
function HealthDot({ row, failed = false }: { row: Quote; failed?: boolean }) {
  const h = feedHealth(row, failed);
  return <span className={`${s.healthDot} ${s[`health${h.colour}`]}`} role="img" aria-label={`${row.name}: ${h.label}. ${h.detail}`} title={`${h.label}: ${h.detail}`} />;
}
function QuoteCard({ row, failed = false, caption }: { row: Quote; failed?: boolean; caption?: string }) {
  return <article className={s.quote}><div className={s.quoteHeading}><span className={s.quoteName}>{row.name}</span><HealthDot row={row} failed={failed} /></div><div className={s.quoteValue}><strong className={s.quotePrice}>{num(row.price)}</strong><span className={tone(row.change_pct)}>{pct(row.change_pct)}</span></div><Spark values={row.series} label={row.name} />{!!row.series?.length && <small className={s.unit}>Daily close history</small>}{row.unit && !/index|points/i.test(row.unit) && <div className={s.unit}>{row.unit}</div>}{caption && <small className={s.unit}>{caption}</small>}<small className={s.unit}>{row.as_of ? time(row.as_of) : "Awaiting quote"}</small></article>;
}
const FO_GROUPS = ["LONG_BUILDUP", "SHORT_BUILDUP", "SHORT_COVERING", "LONG_UNWINDING", "MIXED", "NO_MATERIAL_CHANGE", "UNAVAILABLE"];
const fnoStyle = (group: string) => ({"--fno-colour": group === "LONG_BUILDUP" ? "var(--color-positive)" : group === "SHORT_COVERING" ? "var(--color-info)" : group === "SHORT_BUILDUP" ? "var(--color-negative)" : group === "LONG_UNWINDING" ? "var(--color-warning)" : "var(--color-text-muted)"} as CSSProperties);

export function TwinPulseHome() {
  const [data, setData] = useState<Overview | null>(null), [markets, setMarkets] = useState<Markets | null>(null);
  const [error, setError] = useState(""), [marketError, setMarketError] = useState("");
  const [liveBreadth,setLiveBreadth] = useState<HomeLive|null>(null), [breadthError,setBreadthError] = useState(false);
  const [fnoLive, setFnoLive] = useState<FnoLive|null>(null), [fnoError,setFnoError] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [foGroup, setFoGroup] = useState("LONG_BUILDUP");
  const initialFoSelected = useRef(false);
  const [index, setIndex] = useState<Index | null>(null), [members, setMembers] = useState<CurrentStock[]>([]), [memberState, setMemberState] = useState("");
  const [memberCoverage, setMemberCoverage] = useState("");
  const [allFo, setAllFo] = useState(false);
  const memberController = useRef<AbortController | null>(null);
  const drillRef = useRef<HTMLDivElement | null>(null);
  const [eventLimit,setEventLimit]=useState(20);
  const watchedSymbols=useRef<string[]>([]);
  const previousLive = useRef<HomeLive|null>(null);
  const [changes,setChanges] = useState<{time:string;lines:string[]} | null>(null);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    const busy = new Set<string>();
    async function read<T>(key: string, path: string, accept: (v:T) => void, fail: () => void) {
      if (busy.has(key) || c.signal.aborted) return;
      busy.add(key);
      try { const v = await apiFetch<T>(path, {signal:AbortSignal.any([c.signal, AbortSignal.timeout(20000)])}); if (!c.signal.aborted) accept(v); }
      catch { if (!c.signal.aborted) fail(); } finally { busy.delete(key); }
    }
    const overview = () => read<Overview>("overview", "/api/home/overview", v => {watchedSymbols.current=v.watchlist.map(r=>r.symbol);setData(v);setError("");}, () => setError("Saved research could not be read. Current quotes are checked separately."));
    const sources = () => read<Markets>("markets", "/api/home/markets", v => {setMarkets(v);setMarketError("");}, () => setMarketError("External feed refresh failed; retained values need review."));
    const current = () => {
      setNow(Date.now());
      void read<HomeLive>("live", "/api/home/live", v => {const lines=homeChanges(previousLive.current,v,watchedSymbols.current);if(lines.length)setChanges({time:v.checked_at!,lines});previousLive.current=v;setLiveBreadth(v);setBreadthError(false);}, () => setBreadthError(true));
      void read<FnoLive>("fno", "/api/home/fno-live", v => {setFnoLive(v);setFnoError(false);if (!initialFoSelected.current && v.usable && v.rows.length) {initialFoSelected.current=true;setFoGroup(FO_GROUPS.find(group=>v.rows.some(row=>row.group===group)) || "UNAVAILABLE");}}, () => setFnoError(true));
    };
    void overview(); void sources(); current();
    const a = setInterval(() => { if (!document.hidden) current(); }, 5000);
    const b = setInterval(() => { if (!document.hidden) void overview(); }, 180000);
    const d = setInterval(() => { if (!document.hidden) void sources(); }, 15000);
    const visible = () => { if (!document.hidden) {current();void sources();} };
    document.addEventListener("visibilitychange", visible);
    return () => { c.abort(); clearInterval(a); clearInterval(b); clearInterval(d); document.removeEventListener("visibilitychange", visible); };
  }, [revision]);
  const currentReady = usableHomeLive(liveBreadth, breadthError, now);
  const closing = liveBreadth?.is_market_open === false && !!data?.closing?.usable;
  const display = currentReady ? liveBreadth : closing ? data!.closing! : null;
  const displayReady = !!display;
  const modeLabel = closing ? `Closing review · ${day(display?.session_date)}` : "Current session";
  const selectedIndexName = index?.name;
  useEffect(() => {
    if (!selectedIndexName) return;
    if (closing) return;
    memberController.current?.abort(); const c = new AbortController(); memberController.current = c;
    void apiFetch<{ stocks: CurrentStock[]; covered: number; constituent_count: number; as_of?: string; reason?: string }>(`/api/home/index-members-live?index_name=${encodeURIComponent(selectedIndexName)}`, { signal:AbortSignal.any([c.signal, AbortSignal.timeout(15000)]) }).then(result => {
      if (!c.signal.aborted) {setMembers(result.stocks || []);setMemberState(result.stocks?.length ? "" : result.reason || "Current member quotes unavailable.");setMemberCoverage(`${result.covered}/${result.constituent_count} stored members · ${clockTime(result.as_of)}`);}
    }).catch(() => {if (!c.signal.aborted) {setMembers([]);setMemberState("Current members could not be read. Close and select the index to retry.");}});
    return () => c.abort();
  }, [selectedIndexName,liveBreadth?.checked_at,revision,closing]);
  useEffect(() => { if (index) drillRef.current?.scrollIntoView({block:"nearest"}); }, [index]);
  function openIndex(row: Index) {
    if (index?.name === row.name) return;
    memberController.current?.abort();
    setIndex(row); setMembers([]); setMemberCoverage(""); setMemberState("Reading current member quotes…");
  }
  const primary = ["Nifty 50", "Nifty Bank", "Nifty Midcap 100", "Nifty Smallcap 250", "India VIX"];
  const indices = display?.indices || [];
  const waiting = !markets || markets.cache_status === "WARMING";
  const india = primary.map(name => indices.find(r => r.name === name) || {name,price:null,change_pct:null,status:!liveBreadth || liveBreadth.refreshing ? "PENDING" : "UNAVAILABLE"});
  const usVix = markets?.volatility?.find(r => r.name === "US VIX") || {name:"US VIX",price:null,change_pct:null,status:waiting ? "PENDING" : "UNAVAILABLE"};
  const currentBreadth = closing ? display : currentReady && usableBreadth(liveBreadth,breadthError,now) ? liveBreadth : null;
  const moodInput = liveMoodInput(liveBreadth,breadthError);
  const mood = closing ? assessClosingMood(display) : assessMarketMood(moodInput, now);
  const flow = data?.fii_dii[0];
  const brief = closing ? [mood.state === "UNKNOWN" ? mood.reason || "Closing evidence is incomplete." : `${mood.label}. ${mood.breadth_direction === "DECLINING" ? "Declining" : mood.breadth_direction === "ADVANCING" ? "Advancing" : "Balanced"} stocks shaped the completed session; ${display?.sectors?.leaders.slice(0,2).map(r=>r.index_name).join(" and ") || "no verified sectors"} led relative to Nifty.`, ...externalMarketBrief(marketError ? null : markets,now)] : buildLiveMarketBrief(mood,moodInput,marketError ? null : markets,now);
  const foRows: CurrentFuture[] = usableHomeLive(fnoLive,fnoError,now) ? fnoLive?.rows || [] : closing ? (data?.fno || []).map(r=>({...r,classification_verified:r.group!=="UNAVAILABLE",priority:undefined})) : [];
  const selectedFo = foRows.filter(r => r.group === foGroup).sort((a,b) => (a.priority?.sort_order ?? 99) - (b.priority?.sort_order ?? 99) || a.symbol.localeCompare(b.symbol));
  const unverifiedFo = foRows.filter(r => r.classification_verified === false);
  const requiredFoReference = unverifiedFo.find(r => r.expected_previous_session)?.expected_previous_session;
  const latestFoReference = unverifiedFo.map(r=>r.previous_session).filter(Boolean).sort().at(-1);
  const sectors = display?.sectors;
  const breadthReason = closing ? `${modeLabel}${display?.fresh ? "" : " · Latest closing update pending"}. Updates automatically when completed data arrives.` : breadthError ? "Current acquisition failed. Check Upstox / Data Health." : liveBreadth?.reason || (liveBreadth?.is_market_open === false ? "NSE session closed; current-session panels resume when the market opens." : !liveBreadth ? "Checking current-session data…" : "Current breadth is not ready.");
  const moodTone = mood.state === "STRONG" ? s.up : mood.state === "WEAK" ? s.down : mood.state === "MIXED" ? s.caution : s.neutral;
  const selectedIndexChange = indices.find(r=>r.name===index?.name)?.change_pct;
  const closingSymbols = new Set(display?.members?.[selectedIndexName || ""] || []);
  const shownMembers = closing ? (display?.stocks || []).filter(r=>closingSymbols.has(r.symbol)) : members;
  const sortedMembers = [...shownMembers].filter(r=>closing ? r.as_of===display?.session_date : r.as_of && now-Date.parse(r.as_of)>=0 && now-Date.parse(r.as_of)<=300000).sort((a, b) => ((a.chg_pct ?? 0) - (b.chg_pct ?? 0)) * ((selectedIndexChange ?? 0) < 0 ? 1 : -1));
  return <div className={s.home}>
    <header className={s.homeHead}><div><p className={s.eyebrow}>JOVADO / Home</p><h1>Market overview</h1><p className={s.meta}>India & global markets · Dated evidence, one place.</p></div><div className={s.search}><SymbolSearch showLabel /><button className={s.button} onClick={() => setRevision(v => v + 1)}>Check data</button></div></header>
    {error && <p role="alert" className={s.warning}>{error}</p>}
    {!data && !error && <p className={s.loading} role="status">Reading the shared JOVADO master…</p>}
    <div className={s.healthLegend} aria-label="Data status legend"><span><i className={s.healthGREEN} />Updated</span><span><i className={s.healthYELLOW} />Updating / review</span><span><i className={s.healthRED} />Missing</span><Link href="/data-health#market-feeds">Dates & sources ↗</Link><small>Data status, not price direction or a LIVE guarantee.</small></div>
    <section className={`${s.moodCard} ${moodTone}`} aria-label="Current market mood">
      <div className={s.moodHeading}><div><p className={s.eyebrow}>Market mood · {closing ? "Closing review" : "Current session"}</p><h2>{mood.label}</h2><p className={s.meta}>{mood.state === "UNKNOWN" ? mood.reason || breadthReason : `${closing ? "Closing " + day(mood.as_of) : "As of " + time(mood.as_of)} · ${mood.coverage.covered}/${mood.coverage.universe} stored stocks covered`}</p></div><span className={s.moodBadge}>{mood.state === "UNKNOWN" ? "Waiting" : mood.state === "MIXED" ? "Selective" : mood.state === "STRONG" ? "Positive" : "Defensive"}</span></div>
      {brief.length > 0 ? <p className={s.moodBrief}>{brief.join(" ")}</p> : <p className={s.moodBrief}>{mood.reason || "Waiting for sufficient current-session observations."}</p>}
      <div className={s.moodChecks}><span>Stocks <b>{mood.breadth_direction?.toLowerCase() || "Waiting"}</b></span><span>Nifty <b>{mood.nifty_direction?.toLowerCase() || "Waiting"}</b></span><span>Sectors <b>{mood.sector_direction?.toLowerCase() || "Waiting"}</b></span>{mood.volatility && <span>Volatility <b>{mood.volatility.toLowerCase()}</b></span>}</div>
      <details className={s.source}><summary>Evidence & how mood is read</summary>{mood.evidence.map(line => <p key={line}>{line}</p>)}<p>{mood.methodology}</p><p>{mood.scope}</p></details>
    </section>
    <HomeResearchFocus snapshot={display} futures={foRows} news={markets?.news} newsFailed={!!marketError} now={now} />
    <Panel ribbon eyebrow="India pulse" title="India market pulse" meta={closing ? breadthReason : currentReady ? `Quotes as of ${time(liveBreadth?.as_of)} · Shared feed · UI checks 5s` : breadthReason}>
      <div className={s.indiaRibbon}><HomeBreadthGauge closing={closing} snapshot={currentBreadth} history={currentBreadth?.history} reason={breadthReason} />{india.map(r=><QuoteCard row={r} key={r.name} failed={!closing && breadthError} caption={r.name==="India VIX" ? "Expected volatility" : closing ? "Closing change" : "Current-session change"} />)}</div>
    </Panel><Panel ribbon eyebrow="Global pulse" title="Global futures & volatility" meta="Provider snapshots · A yellow feed marker means delay or review, not that trading is closed">
      {(marketError || markets?.cache_status === "STALE") && <p role="status" className={s.warning}>{marketError || "Cached feed is old; do not treat it as current."}</p>}
      {!markets?.futures.length && <p role="status">{!markets || markets.refreshing || markets.cache_status === "WARMING" ? "Fetching global feeds. This may take a minute…" : "Global futures unavailable; check provider status below."}</p>}
      <div className={s.globalRibbon}>{markets?.futures.map(r => <QuoteCard row={r} failed={!!marketError} key={r.name} caption={r.status === "DELAYED_SNAPSHOT" ? "Delayed feed · Session not verified" : "Snapshot · Session not verified"} />)}<QuoteCard row={usVix} failed={!!marketError} caption="Expected volatility, not direction" /></div>
    </Panel>
    <Panel title="World market ribbon" meta="Cash indices and global indicators"><div className={s.worldGrid}>{markets?.global.map(r => <QuoteCard row={r} failed={!!marketError} key={r.name} />)}</div>{!markets?.global.length && <p role="status">{!markets || markets.refreshing || markets.cache_status === "WARMING" ? "Loading global quote snapshots…" : "Global quotes could not be read. See Data Health."}</p>}</Panel>
    <Panel title="Commodities & currencies" eyebrow="Cross-market context" meta="MCX gold/silver: futures rates, not retail bullion prices."><div className={s.commodityGrid}>{markets?.commodities.map(r => <QuoteCard row={r} failed={!!marketError} key={r.name} />)}</div></Panel>
    <div className={s.atlas}><Panel title="Indices heatmap" eyebrow={closing ? "Closing market atlas" : "Current market atlas"} meta={`${closing ? modeLabel : "Current-session price moves"} · ${displayReady ? closing ? day(display?.as_of) : time(display?.as_of) : "Waiting for fresh quotes"} · Tap to inspect members`} href="/indices">
      <div className={s.indexGrid}>{indices.map(r => <button key={r.name} className={`${s.heatTile} ${tone(r.change_pct)}`} aria-pressed={index?.name === r.name} onClick={() => void openIndex(r)}><span className={s.quoteHeading}>{r.name}<HealthDot row={r} failed={!closing && breadthError} /></span><strong>{pct(r.change_pct)}</strong>{closing && <small>Close {day(r.as_of)}</small>}</button>)}</div>
      {!indices.length && <p role="status">{breadthReason}</p>}
      <p className={s.meta}>{closing ? "Closing change versus the previous stored session. Each index shows its own closing date." : "+ / − versus provider previous close."}</p>
      {index && <div className={s.drill} ref={drillRef}>
        <div className={s.sectionHead}><h3>{index.name}: {selectedIndexChange === null || selectedIndexChange === undefined ? "" : selectedIndexChange < 0 ? "weakest " : "strongest "}member moves</h3><button className={s.button} onClick={() => { memberController.current?.abort(); setIndex(null); }}>Close details</button></div>
        <p className={s.meta}>{closing ? `${shownMembers.length}/${closingSymbols.size} stored members · Closing ${day(display?.session_date)}` : memberCoverage} · Price ranking, not weighted index contribution. Open a stock for dated Delivery, OBV, Seasonality and GCD research.</p>
        {!closing && memberState && <p role="status">{memberState}</p>}
        <div className={s.memberGrid}>{(displayReady ? sortedMembers : []).map(r => {
          const aligned = n(r.vs_nifty_pp) !== null && n(r.vs_sector_pp) !== null && Number(r.vs_nifty_pp) > 0 && Number(r.vs_sector_pp) > 0 && r.above_vwap === true;
          return <Link href={profile(r.symbol)} className={`${s.member} ${aligned ? s.evidenceHighlight : ""}`} key={r.symbol}>
            <strong>{r.symbol} <span className={tone(r.chg_pct)}>{pct(r.chg_pct)}</span></strong>
            {aligned && <span className={s.up}>Leading Nifty + mapped sector · Above VWAP</span>}
            <span className={tone(r.vs_nifty_pp)}>vs Nifty {n(r.vs_nifty_pp) === null ? "Unavailable" : `${num(r.vs_nifty_pp)}pp`}</span>
            <small>₹{num(r.price)} · {(closing ? day(r.as_of) : clockTime(r.as_of))} · Open stock research ↗</small>
          </Link>;
        })}</div><Link className={s.textLink} href="/indices">Full member coverage in Indices ↗</Link>
      </div>}
    </Panel><Panel title="Sector rotation" meta={`${closing ? "Closing sector return minus closing Nifty return" : "Today’s sector return minus today’s Nifty return"} · ${displayReady ? closing ? day(display?.as_of) : clockTime(display?.as_of) : "Awaiting current data"}`} href="/heatmaps">
      {([['Leading Nifty', 'leaders'], ['Weak vs Nifty', 'laggards']] as const).map(([title, key]) => <div className={s.rotation} key={key}><h3>{title}</h3>{sectors?.[key]?.map(r => <div key={r.index_name}><button className={s.sectorButton} onClick={() => { const quote = indices.find(q => q.name === r.index_name); if (quote) void openIndex(quote); }}>{r.index_name} ↗</button><strong className={tone(r.relative_move_pct)}>{num(r.relative_move_pct)}pp</strong><div className={s.rankBar} style={{ width: `${Math.max(2,Math.min(100,Math.abs(r.relative_move_pct) / Math.max(...(sectors.all.map(v => Math.abs(v.relative_move_pct))),1) * 100))}%`, background: r.relative_move_pct >= 0 ? "var(--color-positive)" : "var(--color-negative)" }} /><small className={s.sectorMembers}>{r.advances!==undefined ? `${r.advances} advancing / ${r.declines} declining · ${r.above_vwap}/${r.vwap_covered} above VWAP · ` : ""}{(r.change_pct < 0 ? r.draggers : r.leaders).slice(0,2).map(v => `${v.symbol} ${pct(v.change_pct)}`).join(" · ") || "Member quotes unavailable"}</small></div>)}</div>)}{!sectors?.all.length && <p role="status">Sector comparison needs aligned Nifty and sector observations.</p>}<p className={s.meta}>Relative performance in percentage points, not a 20-session score. Member price ranks are not weighted contributions.</p>
    </Panel></div>
    {currentReady && changes && now-Date.parse(changes.time)<300000 && <section className={`${s.panel} ${s.deskPanel}`}><h2>What changed recently</h2><p className={s.meta}>{clockTime(changes.time)} · Compared with the previous acquired snapshot</p>{changes.lines.map(line=><p key={line}>{line}</p>)}</section>}
    <HomeEvidenceDesk snapshot={display} />
    <HomeTradingDesk live={display} reason={breadthReason} />
    <Panel title="Stock market heatmap" meta={`${closing ? "Closing prices" : "Current-session quotes"} · Top 36 by price × volume proxy · ${displayReady ? closing ? day(display?.as_of) : time(display?.as_of) : "Waiting for fresh data"}`} href="/heatmaps"><div className={s.stockGrid}>{(display?.heatmap || [])?.map(r => <Link className={`${s.heatTile} ${tone(r.change_pct)}`} href={profile(r.symbol)} key={r.symbol}><span>{r.symbol}</span><strong>{pct(r.change_pct)}</strong><small>₹{num(r.price)} · {(closing ? day(r.as_of) : clockTime(r.as_of))}</small></Link>)}</div>{!displayReady && <p role="status">{breadthReason}</p>}<p className={s.meta}>Estimated traded value is a ranking proxy. Tiles open full stock research.</p></Panel>
    <Panel title="F&O positioning map" eyebrow={closing ? "Closing price × open interest" : "Current price × open interest"} meta={closing ? `Completed F&O session ${day(foRows[0]?.as_of)} · Same-contract previous-session comparison` : `Current quotes · Same-contract reference checked separately · ${foRows.length ? time(fnoLive?.as_of) : "Awaiting current data"}`} href="/fno">
      <FnoRestrictionsPanel compact />
      <p className={s.meta}>Colour identifies the group; stronger emphasis means more review checks passed. Review priority is not a success probability.</p>
      <p className={s.meta}>Daily positioning groups need the exact previous completed-session reference. Changes below use each card’s stated baseline.</p>
      {!!unverifiedFo.length && <div className={s.warning} role="status"><p>Live quotes received for {foRows.length} contracts. {unverifiedFo.length} need a matching price/OI reference{requiredFoReference ? ` for ${day(requiredFoReference)}` : ""} before daily groups can be shown.{latestFoReference && requiredFoReference && latestFoReference < requiredFoReference ? ` Latest stored reference: ${day(latestFoReference)}.` : ""} This is a reference-data gap, not a lost Upstox connection.</p><button className={s.button} onClick={()=>{setFoGroup("UNAVAILABLE");setAllFo(false);}}>View {unverifiedFo.length} unverified contracts</button></div>}
      <div className={s.foTabs}>{FO_GROUPS.map(g => <button key={g} aria-pressed={foGroup === g} className={s.foTab} style={fnoStyle(g)} onClick={() => {initialFoSelected.current=true;setFoGroup(g);setAllFo(false);}}>{g.replaceAll("_", " ")}<strong>{foRows.filter(r => r.group === g).length}</strong></button>)}</div>
      {!foRows.length && <p role="status" className={s.meta}>{fnoError ? "Current futures refresh failed. No old contracts substituted." : fnoLive?.reason || "Checking current futures quotes…"}</p>}
      {!!foRows.length && !selectedFo.length && <p role="status" className={s.meta}>No matches in this group. Choose another group above.</p>}
      <div className={s.priorityLegend}><span>◆ Review first</span><span>◇ Watch</span><span>! Caution / unverified</span></div>
      <div className={s.memberGrid}>{selectedFo.slice(0,allFo ? undefined : 18).map(r => <article key={r.symbol} className={`${s.member} ${s.fnoMember} ${r.priority?.level === "REVIEW_FIRST" ? s.priorityFirst : r.priority?.level === "WATCH" ? s.priorityWatch : s.priorityCaution}`} style={fnoStyle(r.group)}>
        <Link href={profile(r.symbol)}><strong>{r.symbol} ↗ <span className={s.priorityBadge}>{r.priority?.level === "REVIEW_FIRST" ? "◆" : r.priority?.level === "WATCH" ? "◇" : "!"} {r.priority?.label || (closing ? "Closing review" : "Unverified")}</span></strong></Link>
        <span>Price {pct(r.price_change_pct)} · OI {pct(r.oi_change_pct)}</span><small>Baseline {day(r.previous_session)} · Expiry {day(r.expiry)}</small>{r.quote_as_of && <small>Quote {clockTime(r.quote_as_of)}</small>}
        {r.group === "UNAVAILABLE" && r.reason && <span className={s.caution}>{r.reason}</span>}
        {r.rollover_window && <span className={s.caution}>Near expiry / rollover caution</span>}
        <details className={s.priorityDetails}><summary>{closing ? "Closing calculation basis" : "Why this priority?"}</summary>{(r.priority?.reasons || [r.reason || (closing ? "Price and OI changes compare the same futures contract over two completed stored sessions. Live VWAP confirmation does not apply to this closing review." : "Current confirmation incomplete.")]).map(v => <p key={v}>{v}</p>)}{r.priority?.checks?.map(v=><p key={v.name}>{v.name}: {v.state?.toLowerCase()} · {v.detail}</p>)}{r.priority?.thresholds?.min_current_session_turnover_proxy_inr && <p>Review liquidity gate: ₹{num(r.priority.thresholds.min_current_session_turnover_proxy_inr/10000000)} Cr estimated current-session turnover.</p>}<p>{r.priority?.scope}</p></details>
      </article>)}</div>{selectedFo.length>18 && <button className={s.button} onClick={() => setAllFo(v=>!v)}>{allFo ? "Show first 18" : `Show all ${selectedFo.length}`}</button>}<p className={s.meta}>{selectedFo.length} in this group · {foRows.length} {closing ? "completed-session" : "current source-covered"} stock-futures contracts. Missing VWAP, relative strength or a matching baseline is not a passed check.</p>
    </Panel>
    <HomeOptions closing={closing ? data?.closing_options || [] : null} />
    <div className={s.twins}><Panel title="Institutional cash flow" eyebrow="FII / DII" meta={`₹ crore · Report ${day(flow?.date)} · Not live institutional orders`}>
      {flow ? <><div className={s.flowCards}>{([['FII', 'fii'], ['DII', 'dii']] as const).map(([label, key]) => <div key={key}><h3>{label}</h3><strong className={tone(flow[`${key}_net`])}>{num(flow[`${key}_net`])}</strong><small>Buy {num(flow[`${key}_buy`])} · Sell {num(flow[`${key}_sell`])}</small></div>)}</div><div className={s.flowChart} role="img" aria-label="Last 20 reports: paired FII and DII net flows, positive above zero and negative below"><div className={s.zeroLine} />{[...data!.fii_dii.slice(0, 20)].reverse().map(r => { const max = Math.max(...data!.fii_dii.slice(0, 20).flatMap(v => [Math.abs(Number(v.fii_net)), Math.abs(Number(v.dii_net))]), 1); return <div className={s.flowPair} key={r.date} title={`${day(r.date)}: FII ${num(r.fii_net)}, DII ${num(r.dii_net)} crore`}>{[r.fii_net, r.dii_net].map((v, i) => <span key={i} style={{ height: `${Math.abs(Number(v)) / max * 46}%`, top: Number(v) >= 0 ? `${50 - Math.abs(Number(v)) / max * 46}%` : "50%", background: i === 0 ? "var(--color-info)" : "var(--color-positive)" }} />)}</div>; })}</div><p className={s.meta}>Blue: FII · Teal: DII · Above/below centre = net buy/sell · 20 reported sessions</p><div className={s.miniGrid}>{Object.entries(data!.flow_totals).map(([label, r]) => <div className={s.mini} key={label}><b>{label} · {r.sessions} sessions</b><span>FII <em className={tone(r.fii_net)}>{num(r.fii_net)}</em></span><span>DII <em className={tone(r.dii_net)}>{num(r.dii_net)}</em></span></div>)}</div><details className={s.source}><summary>Exact daily values & provenance</summary><p>{data!.fii_scope}</p>{data!.fii_dii.slice(0, 20).map(r => <p key={r.date}>{day(r.date)} · FII {num(r.fii_net)} · DII {num(r.dii_net)} Cr</p>)}</details></> : <p>Verified cash flow report unavailable.</p>}
    </Panel><Panel title="News & upcoming macro events" meta="Official sources only · Not complete breaking-news coverage">
      {markets?.news?.headlines?.slice(0, 6).map((r, i) => <a className={s.news} key={i} href={r.url} target="_blank" rel="noopener noreferrer"><small>{r.source} · {time(r.published_at)}</small><strong>{r.title} ↗</strong></a>)}
      <details className={s.source}><summary>Indian results, ex-dates & announcements ({markets?.news?.india_events?.rows.length ?? 0})</summary><p className={s.meta}>NSE · Next 14 days and recent announcements · Date-only events have no confirmed release time · Checked {time(markets?.news?.india_events?.checked_at)}</p>{[...(markets?.news?.india_events?.rows || [])].sort((a,b)=>Number(data?.watchlist.some(w=>w.symbol===b.symbol))-Number(data?.watchlist.some(w=>w.symbol===a.symbol)) || a.date.localeCompare(b.date)).slice(0,eventLimit).map((r,i)=><a key={`${r.symbol}-${r.kind}-${i}`} className={`${s.news} ${data?.watchlist.some(w=>w.symbol===r.symbol)?s.evidenceHighlight:""}`} href={r.url} target="_blank" rel="noopener noreferrer"><strong>{r.symbol}{data?.watchlist.some(w=>w.symbol===r.symbol)?" · In your watchlist":""}</strong><span>{r.title}</span><small>{day(r.date)} · {r.kind === "action" ? "Ex-date" : r.kind === "meeting" ? "Board meeting · Time not published" : "Announcement"}</small></a>)}{(markets?.news?.india_events?.rows.length || 0)>eventLimit && <button className={s.button} onClick={()=>setEventLimit(v=>v+20)}>Show 20 more events</button>}</details>
      <h3 className={s.subhead}>Global events · Next 14 days</h3>{markets?.news?.events?.slice(0, 5).map((r, i) => <p className={s.event} key={i}><strong>{r.title}</strong><span>{r.starts_at.length===10?`${day(r.starts_at)}${r.ends_on&&r.ends_on!==r.starts_at?" – "+day(r.ends_on):""} · US dates, time not supplied`:time(r.starts_at)} · {r.source}</span></p>)}{!markets?.news?.events?.length && <p className={s.meta}>Calendar feed unavailable or no verified upcoming events. This does not mean there are no market-moving events.</p>}{markets?.news?.issues?.map(r => <p className={s.caution} key={r}>{r}</p>)}<p className={s.meta}>No guessed forecasts, surprise scores or geopolitical-impact predictions.</p>
    </Panel></div>
    <div className={s.twins}><Panel title="Seasonality continuity" meta={data?.seasonality.scope} href="/research/seasonality"><div className={s.seasonGrid}><b>Stock</b>{data?.seasonality.months.map(m => <b key={m}>{month(m)}</b>)}{data?.seasonality.stocks.map(r => <div className={s.seasonRow} key={r.symbol}><Link href={profile(r.symbol)}>{r.symbol}</Link>{data.seasonality.months.map(m => { const v = r.months.find(v => v.month === m); return <div key={m} className={`${s.seasonCell} ${tone(v?.average)}`}><strong>{pct(v?.average)}</strong><small>{v ? `${num(v.win_rate, 0)}% win · ${v.years}Y` : "No history"}</small></div>; })}</div>)}</div><p className={s.meta}>Completed historical months only, not a forecast. No claim that every symbol has equal history.</p></Panel><Panel title="GCD • next 14 days" meta={`Completed batch ${day(data?.gcd?.as_of_date)} · ${data?.gcd?.processing_error_count ?? "—"} processing errors`} href="/scan"><div className={s.timeline}>{data?.gcd_candidates.map((r, i) => <Link key={`${r.symbol}-${i}`} href={profile(r.symbol)}><strong>{r.symbol}</strong><span>{r.days_to_window === 0 ? "Active / starts now" : `In ${r.days_to_window} days`}</span><small>{r.stage.replaceAll("_", " ")}</small></Link>)}</div>{!data?.gcd_candidates.length && <p>No stored candidates in this window.</p>}<p className={s.meta}>First 12 ranked windows, not all cycles. Historical cycle evidence is separate from present confirmation.</p></Panel></div>
    <Panel title="Delivery & OBV evidence" meta={`Completed context ${day(data?.price_as_of)} · First 24 of up to 250 alphabetical scanner-context rows · Delivery bands use historical variability`} href="/heatmaps"><div className={s.memberGrid}>{data?.participation.slice(0, 24).map(r => <Link href={profile(r.symbol)} key={r.symbol} className={s.member}><strong>{r.symbol}</strong><span>Delivery {r.deliv_state || "Unavailable"} · OBV {r.obv_trend || "Unavailable"}</span><small>{day(r.date)}</small></Link>)}</div>{!data?.participation.length && <p>Matching-date scanner context is not ready.</p>}</Panel>
    <Panel title="New scanner matches" meta="New versus the previous completed run · First 24 across Daily Breakout and VCP · No Home-only liquidity gate" href="/scan"><div className={s.memberGrid}>{data?.scanner_matches.map(r => <Link href={profile(r.symbol)} key={`${r.scanner_id}-${r.symbol}`} className={s.member}><strong>{r.symbol}</strong><span>{r.scanner_id === "native_03_vcp_daily" ? "VCP Daily" : "Daily Breakout"}</span><small>{day(r.as_of_date)} vs {day(r.previous_session)}</small></Link>)}</div>{!data?.scanner_matches.length && <p>No verified new matches, or a comparison run is unavailable.</p>}</Panel>
    <Panel title="My watchlist" meta={`First 20 saved stocks · ${closing ? "Closing prices" : "Current quotes"} with separately dated research`} href="/watchlist"><LiveWatchlist items={data?.watchlist || []} live={display} /></Panel>
    <footer className={s.panel}><div className={s.sectionHead}><div><h2>Data trust & alert evidence</h2><p className={s.meta}>No page visit sends a Telegram message or starts a scan.</p></div><Link className={s.textLink} href="/data-health">Data Health ↗</Link><Link className={s.textLink} href="/alerts">Alert Control ↗</Link></div><details className={s.source}><summary>Coverage, source gaps and latest delivery records</summary>{[...(data?.gaps || []), ...(markets?.issues || [])].map(r => <p key={r}>{r}</p>)}{data?.recent_alerts.map((r, i) => <p key={i}>{r.category} · {r.status} · {time(r.delivered_at)}</p>)}</details><p className={s.meta}>Research context only. Relative strength, historical returns and OI classifications are not automatic trade calls.</p></footer>
  </div>;
}
