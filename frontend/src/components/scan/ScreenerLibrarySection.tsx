"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { getIndices, type IndexValue } from "@/lib/api";
import { groupUniverseIndices } from "@/lib/screener-library";
import { getSmaResults, type SmaResponse, type SmaSettings, type SmaTimeframe } from "@/lib/technical-screener";
import { SMA_GROUPS, cardsForTimeframe, cardForSettings, filterSortSmaRows, type SmaCard, type SortKey } from "@/lib/sma-cards";
import { EodScreenerSection } from "./EodScreenerSection";
import { CustomDailySection } from "./CustomDailySection";
import { CustomSmaSection } from "./CustomSmaSection";
import { RelativeStrengthSection } from "./RelativeStrengthSection";
import { StockeZeeAudit } from "./StockeZeeAudit";
import styles from "./screener-library.module.css";

type Tab = "Technical" | "Fundamental" | "Custom" | "Saved" | "StockeZee Audit";
const KEY = "jovado.technical-screener.sma.saved.v1";
const initial: SmaSettings = { condition: "cross_above", period: 20, long_period: 200, proximity_pct: 1, index_name: "" };
const families = [
  ["sma", "SMA", "Simple moving average"], ["ohlc", "OHLC", "Open, high, low and close"],
  ["price-action", "Price Action", "Narrow ranges and breakouts"], ["candlestick", "Candlestick Patterns", "Candle formations"],
  ["fibonacci", "Fibonacci", "Retracement levels"], ["vwap", "VWAP", "Volume-weighted price"],
  ["pivot", "Pivot Point", "Pivot levels"], ["overlay", "Overlay", "Bands, SAR and Ichimoku"],
  ["trend", "Trend Indicator", "Trend and momentum"], ["relative-strength", "Relative Strength", "Stock and sector leaders"], ["volume", "Volume Based", "Volume and money flow"],
  ["delivery", "Delivery", "Delivery participation"], ["oscillators", "Overbought / Sold", "RSI and oscillators"],
];
const familyCounts: Record<string, number | undefined> = {
  "relative-strength": 2, ohlc: 26, "price-action": 10, candlestick: 16, trend: 34, delivery: 13, vwap: 2, volume: 11, oscillators: 17,
};
const price = (value?: number | null) => value == null ? "—" : value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signature = (s: SmaSettings) => JSON.stringify([
  s.timeframe ?? "1D", s.condition, s.period, s.long_period, s.proximity_pct, s.index_name,
]);
const hourlyClock = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
});
const signalLabel = (time?: string | null, day?: string | null) =>
  time ? `${hourlyClock.format(new Date(time))} IST` : day ?? "Unavailable";
function validSaved(value: unknown): value is SmaSettings {
  if (!value || typeof value !== "object") return false;
  const s = value as SmaSettings;
  return (s.timeframe === undefined || s.timeframe === "1D" || s.timeframe === "1H") && !!cardForSettings(s) && typeof s.index_name === "string" && Number.isFinite(s.proximity_pct) && s.proximity_pct > 0 && s.proximity_pct <= 10;
}

export function ScreenerLibrarySection() {
  const [tab, setTab] = useState<Tab>("Technical");
  const [legacySmaOpen, setLegacySmaOpen] = useState(false);
  const [family, setFamily] = useState("sma");
  const [view, setView] = useState<"library" | "results">("library");
  const [settings, setSettings] = useState<SmaSettings>(initial);
  const [indices, setIndices] = useState<IndexValue[]>([]);
  const [indicesError, setIndicesError] = useState<string | null>(null);
  const [result, setResult] = useState<{ key: string; data: SmaResponse } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [search, setSearch] = useState("");
  const [librarySearch, setLibrarySearch] = useState("");
  const [group, setGroup] = useState("");
  const [signal, setSignal] = useState("");
  const [savedOnly, setSavedOnly] = useState(false);
  const [expanded, setExpanded] = useState<string[]>([]);
  const [status, setStatus] = useState("MATCH");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [sort, setSort] = useState<{ key: SortKey; descending: boolean }>({ key: "change_pct", descending: true });
  const [columns, setColumns] = useState({ date: true, change: true, previous: true, distance: false });
  const [saved, setSaved] = useState<SmaSettings[]>([]);
  const [saveError, setSaveError] = useState<string | null>(null);
  const timeframe = settings.timeframe ?? "1D";
  const isHourly = timeframe === "1H";
  const timeframeLabel = isHourly ? "1H" : "Daily";
  const cards = cardsForTimeframe(timeframe);
  const key = signature(settings);
  const selected = cardForSettings(settings)!;
  const maCross = settings.condition.startsWith("ma_");
  const near = settings.condition.startsWith("near_");
  const eodFamily = family === "delivery" || family === "ohlc" || family === "volume" || family === "oscillators" ||
    family === "price-action" || family === "candlestick" || family === "trend" || family === "vwap" ? family : null;
  const showResults = view === "results" && (tab === "Technical" || tab === "Saved") && family === "sma";

  useEffect(() => {
    let active = true;
    void getIndices().then(data => { if (active) { setIndices(data.indices); setIndicesError(null); } }).catch(() => { if (active) setIndicesError("Index list could not load. All stocks remains available."); });
    try { const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]"); if (Array.isArray(value)) setSaved(value.filter(validSaved)); } catch { /* Ignore invalid browser preferences. */ }
    return () => { active = false; };
  }, [refresh]);
  useEffect(() => {
    if (!showResults) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function load(first: boolean) {
      if (first) {
        setLoading(true);
        setError(null);
      }
      try {
        if (first || document.visibilityState === "visible") {
          const data = await getSmaResults(settings, controller.signal);
          if (!controller.signal.aborted) {
            setResult({ key, data });
            setError(null);
          }
        }
      } catch (err: unknown) {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Results could not load. Try again.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          if (isHourly) timer = setTimeout(() => void load(false), 60_000);
        }
      }
    }

    void load(true);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [key, settings, isHourly, showResults, refresh]);
  const data = result?.key === key ? result.data : null;
  const grouped = useMemo(() => groupUniverseIndices(indices), [indices]);
  const rows = useMemo(() => filterSortSmaRows(data?.rows ?? [], search, status, sort.key, sort.descending), [data, search, status, sort]);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  useEffect(() => { setPage(1); }, [key, status, search, pageSize, sort]);
  function update(patch: Partial<SmaSettings>) { setSettings(current => ({ ...current, ...patch })); }
  function chooseTimeframe(nextTimeframe: SmaTimeframe) {
    if (nextTimeframe === timeframe) return;
    const next = { ...settings, timeframe: nextTimeframe };
    setSettings(cardForSettings(next) ? next : { ...next, ...initial, index_name: settings.index_name });
    setExpanded([]);
  }
  function cardSettings(card: SmaCard): SmaSettings { return { ...settings, timeframe: card.timeframe, condition: card.condition, period: card.period, long_period: card.longPeriod }; }
  function openCard(card: SmaCard, preset?: SmaSettings) { setSettings(preset ?? cardSettings(card)); setView("results"); setFamily("sma"); setSearch(""); setStatus("MATCH"); }
  function toggleSaved(preset: SmaSettings) {
    const id = signature(preset);
    const next = saved.some(s => signature(s) === id) ? saved.filter(s => signature(s) !== id) : [...saved, preset];
    try { localStorage.setItem(KEY, JSON.stringify(next)); setSaved(next); setSaveError(null); } catch { setSaveError("This browser could not save your filter."); }
  }
  function changeSort(sortKey: SortKey) { setSort(current => ({ key: sortKey, descending: current.key === sortKey ? !current.descending : sortKey !== "symbol" })); }
  function exportCsv() {
    const q = (value: unknown) => `"${String(value ?? "").replaceAll('"', '""')}"`;
    const content = [["Symbol", "Name", "Timeframe", "Signal time", "Close", "Change", "Change %", "Previous close", "Previous date", "Compared value", "Reference SMA", "Distance %", "Status", "Reason", "Condition", "Period", "Long period", "Near %", "Universe"], ...rows.map(r => [r.symbol, r.name, timeframe, r.as_of_time ?? r.as_of_date, r.close, r.change, r.change_pct, r.prev_close, r.previous_time ?? r.previous_date, r.lhs, r.rhs, r.distance_pct, r.status, r.reason, settings.condition, settings.period, maCross ? settings.long_period : "", near ? settings.proximity_pct : "", settings.index_name || "All stocks"])].map(row => row.map(q).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff", content], { type: "text/csv;charset=utf-8;" }));
    const anchor = document.createElement("a"); anchor.href = url; anchor.download = `${selected.id.replaceAll(":", "-")}-${data?.as_of_date ?? "results"}.csv`; anchor.click(); URL.revokeObjectURL(url);
  }
  function renderCard(card: SmaCard, preset = cardSettings(card)) {
    const isSaved = saved.some(s => signature(s) === signature(preset));
    return <article className={`${styles.card} ${card.signal === "Bullish" ? styles.bullishCard : styles.bearishCard}`} key={signature(preset)}>
      <button type="button" className={styles.cardMain} aria-label={card.title} onClick={() => openCard(card, preset)}><h4>{card.title}</h4><p>{card.description}</p><div className={styles.badges}><span>{card.timeframe === "1H" ? "1H" : "Daily"}</span><span>{card.signal}</span>{preset.index_name && <span>{preset.index_name}</span>}</div><div className={styles.cardFooter}><strong>View matching stocks <span aria-hidden="true">›</span></strong><small>NSE · {card.timeframe === "1H" ? "1H CLOSE" : "EOD"}</small></div></button>
      <button type="button" className={styles.star} aria-label={`${isSaved ? "Unsave" : "Save"} ${card.title}`} aria-pressed={isSaved} onClick={() => toggleSaved(preset)}>{isSaved ? "★" : "☆"}</button>
    </article>;
  }
  const displayedCards = cards.filter(card => `${card.title} ${card.description}`.toLowerCase().includes(librarySearch.toLowerCase()) && (!group || card.condition === group) && (!signal || card.signal === signal) && (!savedOnly || saved.some(s => cardForSettings(s)?.id === card.id)));
  const sortHeader = (label: string, sortKey: SortKey) => <button type="button" onClick={() => changeSort(sortKey)} aria-label={`Sort by ${label}`}>{label}<span aria-hidden="true">{sort.key === sortKey ? sort.descending ? " ↓" : " ↑" : " ↕"}</span></button>;

  return <section className={styles.library} aria-label="Screener library">
    <div className={styles.workspace}>
      <aside className={styles.sidebar} aria-label="Indicator families"><div className={styles.sidebarHeading}><strong>Screeners</strong><span>Choose an indicator</span></div><p className={styles.eyebrow}>INDICATOR FAMILIES</p>{families.map(([id, label, detail]) => <button type="button" key={id} aria-pressed={family === id} onClick={() => { setFamily(id); setTab("Technical"); setView("library"); }}><span><strong>{label}</strong><small>{detail}</small></span><span className={styles.count}>{id === "sma" ? cards.length : familyCounts[id] ?? "Later"}</span></button>)}</aside>
      <div className={styles.content}>
        <nav className={styles.tabs} aria-label="Screener sections">{(["Technical", "Fundamental", "Custom", "Saved", "StockeZee Audit"] as const).map(label => <button type="button" aria-pressed={tab === label} key={label} onClick={() => { setTab(label); setView("library"); if (label === "Saved" && !eodFamily) setFamily("sma"); }}>{label}{label === "Saved" && !eodFamily && saved.length ? ` (${saved.length})` : ""}</button>)}</nav>
        {family === "sma" && (tab === "Technical" || showResults) && (
          <div className={styles.timeframes} role="group" aria-label="SMA timeframe">
            <button type="button" aria-pressed={!isHourly} onClick={() => chooseTimeframe("1D")}>Daily</button>
            <button type="button" aria-pressed={isHourly} onClick={() => chooseTimeframe("1H")}>1H</button>
          </div>
        )}
        {tab === "StockeZee Audit" && <StockeZeeAudit />}
        {tab === "Fundamental" && <div className={styles.panel}><h3>Fundamental screeners — later phase</h3><p className={styles.secondary}>Valuation, growth and financial health follow the technical categories.</p><Link className={styles.action} href="/research/stock-profile">Open Research →</Link></div>}
        {(tab === "Custom" || tab === "Saved") && <CustomDailySection indices={indices} indicesError={indicesError} savedOnly={tab === "Saved"} />}
        {tab === "Custom" && <details className={styles.method} onToggle={event => setLegacySmaOpen(event.currentTarget.open)}>
          <summary>Existing SMA custom filters</summary>
          {legacySmaOpen && <CustomSmaSection indices={indices} indicesError={indicesError} />}
        </details>}
        {(tab === "Technical" || tab === "Saved") && eodFamily &&
          <EodScreenerSection key={`${eodFamily}:${tab}`} family={eodFamily} indices={indices} indicesError={indicesError} savedOnly={tab === "Saved"}/>}
        {tab === "Technical" && family === "relative-strength" && <RelativeStrengthSection />}
        {tab === "Technical" && family !== "sma" && family !== "relative-strength" && !eodFamily && <div className={styles.panel}><p className={styles.eyebrow}>COMING NEXT</p><h2>{families.find(([id]) => id === family)?.[1]}</h2><p className={styles.secondary}>This family will be added after its conditions, settings and data coverage are verified.</p><button type="button" onClick={() => setFamily("sma")}>Browse SMA screeners</button></div>}
        {(tab === "Technical" || tab === "Saved") && family === "sma" && view === "library" && <>
          <div className={styles.heading}><div><p className={styles.eyebrow}>TECHNICAL SCREENERS · NSE · {isHourly ? "1H CLOSE" : "END-OF-DAY"}</p><h2>{tab === "Saved" ? "Saved SMA screeners" : "SMA Screener"}</h2><p className={styles.secondary}>Choose a named condition. Open its card to see matching stocks.</p></div><span className={styles.source}>{tab === "Saved" ? saved.length : cards.length} conditions · {tab === "Saved" ? "Daily and 1H" : timeframeLabel}</span></div>
          {tab === "Technical" && <><div className={styles.toolbar}><label className={styles.grow}>Search screeners<input aria-label="Search SMA screeners" placeholder="Try ‘65 SMA’ or ‘cross above’…" value={librarySearch} onChange={event => setLibrarySearch(event.target.value)}/></label><label>Screener group<select aria-label="SMA screener group" value={group} onChange={event => setGroup(event.target.value)}><option value="">All groups</option>{SMA_GROUPS.map(g => <option key={g.id} value={g.id}>{g.label}</option>)}</select></label><label>Signal profile<select aria-label="SMA signal profile" value={signal} onChange={event => setSignal(event.target.value)}><option value="">All profiles</option><option>Bullish</option><option>Bearish</option></select></label><label className={styles.check}><input type="checkbox" checked={savedOnly} onChange={event => setSavedOnly(event.target.checked)}/>Saved only</label></div><p className={styles.secondary}>SMA periods: {isHourly ? "10, 20, 50, 100, 200" : "5, 10, 15, 20, 50, 65, 100, 200"}. Two-SMA crossover conditions are grouped separately below.</p>{!displayedCards.length && <p className={styles.empty}>No conditions match these filters.</p>}{SMA_GROUPS.map(g => {
            const cards = displayedCards.filter(c => c.condition === g.id);
            if (!cards.length) return null;
            const all = expanded.includes(g.id) || !!librarySearch;
            return <section className={styles.conditionGroup} key={g.id} aria-label={g.label}><div className={styles.groupHeading}><div><h3>{g.label}</h3>{g.id.startsWith("ma_") && <p className={styles.secondary}>Two averages · fixed, clearly named pairs</p>}</div>{cards.length > 6 && <button type="button" aria-expanded={all} onClick={() => setExpanded(current => current.includes(g.id) ? current.filter(id => id !== g.id) : [...current, g.id])}>{all ? "Show fewer" : `View all (${cards.length})`} <span aria-hidden="true">⌄</span></button>}</div><div className={styles.cardGrid}>{(all ? cards : cards.slice(0, 6)).map(card => renderCard(card))}</div></section>;
          })}</>}
          {tab === "Saved" && <>{saved.length ? <div className={styles.cardGrid}>{saved.map(preset => renderCard(cardForSettings(preset)!, preset))}</div> : <p className={styles.empty}>No saved screeners yet. Use the star on a condition card to save it.</p>}</>}
        </>}
        {saveError && <p role="alert">{saveError}</p>}
        {showResults && <section aria-label="SMA results">
          <button type="button" className={styles.back} onClick={() => setView("library")}>← All SMA screeners</button>
          <div className={styles.heading}><div><p className={styles.eyebrow}>SMA · NSE · {isHourly ? "1H CLOSE" : "END-OF-DAY"}</p><h2>{selected.title}{isHourly ? " · 1H" : ""}</h2><p className={styles.secondary}>{selected.description}</p></div><button type="button" aria-pressed={saved.some(s => signature(s) === key)} onClick={() => toggleSaved(settings)}>{saved.some(s => signature(s) === key) ? "★ Saved" : "☆ Save screener"}</button></div>
          <div className={styles.switcher}><div><strong>SWITCH CONDITION</strong><span>{SMA_GROUPS.find(g => g.id === selected.condition)?.label}</span></div><div className={styles.switchButtons}>{cards.filter(c => c.condition === selected.condition).map(card => <button type="button" key={card.id} aria-pressed={card.id === selected.id} onClick={() => openCard(card)}>{card.title}</button>)}</div></div>
          <div className={styles.resultPanel}>
            <div className={styles.toolbar}><label>Rows per page<select aria-label="Rows per page" value={pageSize} onChange={event => setPageSize(Number(event.target.value))}>{[10,25,50,100].map(n => <option key={n} value={n}>{n} rows</option>)}</select></label><label className={styles.grow}>Search stocks<input aria-label="Search result stocks" value={search} onChange={event => setSearch(event.target.value)} placeholder="Search by name or symbol…"/></label><label>Universe<select aria-label="Screener universe" value={settings.index_name} onChange={event => update({ index_name: event.target.value })}><option value="">All stocks</option>{grouped.map(g => <optgroup label={g.category} key={g.category}>{g.indices.map(index => <option key={index.index_name} value={index.index_name}>{index.index_name}</option>)}</optgroup>)}</select></label>{near && <label>Near distance<select aria-label="SMA proximity percent" value={settings.proximity_pct} onChange={event => update({ proximity_pct: Number(event.target.value) })}>{[0.25,0.5,1,2,3,5].map(p => <option key={p} value={p}>Within {p}%</option>)}</select></label>}<button type="button" disabled={!rows.length || loading || !data} onClick={exportCsv}>Export CSV</button><button type="button" onClick={() => setRefresh(r => r + 1)}>Refresh</button></div>
            <div className={styles.tableTools}><label>Results<select aria-label="Screener result status" value={status} onChange={event => setStatus(event.target.value)}><option value="MATCH">Matches</option><option value="DATA_REQUIRED">Not evaluated</option><option value="ALL">All records</option></select></label><span aria-live="polite">{loading || (!data && !error) ? "Calculating…" : error ? "Results unavailable" : `${rows.length ? (currentPage-1)*pageSize+1 : 0}–${Math.min(currentPage*pageSize,rows.length)} of ${rows.length}`}</span><button type="button" disabled={currentPage === 1} onClick={() => setPage(p => p-1)}>Prev</button><button type="button" disabled={currentPage === pageCount} onClick={() => setPage(p => p+1)}>Next</button><details className={styles.columns}><summary>Columns</summary><div>{([['date','Signal date'],['change','Change vs prev close'],['previous','Previous close'],['distance','Distance %']] as const).map(([id,label]) => <label key={id}><input type="checkbox" checked={columns[id]} onChange={event => setColumns(current => ({...current,[id]:event.target.checked}))}/>{label}</label>)}</div></details></div>
            {error && <p className={styles.empty} role="alert">{error}</p>}
            {data && !loading && !error && <><div className={styles.tableWrap}><table><thead><tr><th aria-sort={sort.key === "symbol" ? sort.descending ? "descending" : "ascending" : "none"}>{sortHeader("Symbol","symbol")}</th>{columns.date && <th>{isHourly ? "Candle close time" : "Signal date"}</th>}<th aria-sort={sort.key === "close" ? sort.descending ? "descending" : "ascending" : "none"}>{sortHeader("Close price","close")}</th>{columns.change && <th aria-sort={sort.key === "change_pct" ? sort.descending ? "descending" : "ascending" : "none"}>{sortHeader("Change vs prev close","change_pct")}</th>}{columns.previous && <th>{sortHeader("Prev close","prev_close")}</th>}{maCross && <th>{sortHeader(`${settings.period} SMA`,"lhs")}</th>}<th aria-sort={sort.key === "rhs" ? sort.descending ? "descending" : "ascending" : "none"}>{sortHeader(`${maCross ? settings.long_period : settings.period} SMA`,"rhs")}</th>{columns.distance && <th>Distance %</th>}<th>Details</th></tr></thead><tbody>{rows.slice((currentPage-1)*pageSize,currentPage*pageSize).map(row => <tr key={row.symbol}><td><div className={styles.stockCell}><a className={styles.chartLink} href={`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(`NSE:${row.symbol}`)}`} target="_blank" rel="noopener noreferrer" aria-label={`Open ${row.symbol} in TradingView`}>TV</a><Link href={`/research/stock-profile/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></div></td>{columns.date && <td>{signalLabel(row.as_of_time, row.as_of_date)}</td>}<td className={styles.number}>{price(row.close)}</td>{columns.change && <td className={`${styles.number} ${(row.change_pct ?? 0) >= 0 ? styles.up : styles.down}`}>{row.change == null ? "—" : `${row.change > 0 ? "+" : ""}${price(row.change)} (${row.change_pct?.toFixed(2)}%)`}</td>}{columns.previous && <td className={styles.number} title={signalLabel(row.previous_time, row.previous_date)}>{price(row.prev_close)}</td>}{maCross && <td className={styles.number}>{price(row.lhs)}</td>}<td className={styles.number}>{price(row.rhs)}</td>{columns.distance && <td className={styles.number}>{row.distance_pct == null ? "—" : `${row.distance_pct.toFixed(2)}%`}</td>}<td><details><summary>{row.status === "DATA_REQUIRED" ? "Not evaluated" : row.status === "MATCH" ? "Matched" : "Not matched"}</summary>{row.reason ? <p>{row.reason}</p> : <><p>Latest: {price(row.lhs)} vs {price(row.rhs)}</p>{row.previous_lhs != null && <p>Previous: {price(row.previous_lhs)} vs {price(row.previous_rhs)}</p>}</>}<Link href={`/trend-analyzer?symbol=${encodeURIComponent(row.symbol)}`}>Open Trend →</Link></details></td></tr>)}</tbody></table>{!rows.length && <p className={styles.empty}>{data.coverage.evaluated === 0 && data.coverage.needs_data > 0 ? "Required candle history is missing. Select Not evaluated to see the affected stocks." : "No stocks match these filters in the available data."}</p>}</div><p className={styles.coverage}>{isHourly ? (data.as_of_duration_minutes === 55 ? "Muhurat 55-minute close" : "Target candle close") : "Data as of"} <strong>{signalLabel(data.as_of_time, data.as_of_date)}</strong> · {data.coverage.evaluated} of {data.coverage.total} evaluated · {data.coverage.matches} matches · {data.coverage.needs_data} not evaluated{isHourly && data.checked_at && <> · Last checked {signalLabel(data.checked_at)}</>}</p>{!isHourly && data.expected_date && data.expected_date !== data.as_of_date && <p className={styles.coverage}>Awaiting the official daily file for {data.expected_date}. Results shown use the stored session above.</p>}</>}
          </div>
          {indicesError && <p role="alert">{indicesError}</p>}<p className={styles.secondary}>{indices.length} index choices · All stocks includes stocks outside these indices. Missing history remains separate from a failed condition.</p>
          <details className={styles.method}><summary>About this calculation</summary><p>SMA is the sum of the last N completed {isHourly ? "hourly" : "daily"} closing prices divided by N. A fresh crossover compares the previous and latest candles; equality on the latest candle does not count. {near && `Near means within ${settings.proximity_pct}% on the selected side.`} {maCross && `This condition compares ${settings.period} SMA with ${settings.long_period} SMA, not price with one average.`}</p><p>{isHourly ? "Regular signals use full 60-minute candles aligned to the NSE session open. Muhurat 2026 uses the confirmed 55-minute common cash session. Results check for confirmed data every minute while this view is visible." : "Stored NSE daily closes. The results use the latest completed daily session."}</p></details>
        </section>}
      </div>
    </div>
  </section>;
}
