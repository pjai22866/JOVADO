"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";

type Window = { status: string; group?: string; price_change_pct?: number; oi_change_pct?: number; counts?: Record<string, number>; last_three?: string[]; reason?: string };
type Contract = { expiry: string; rollover_watch: boolean; windows: Record<string, Window> };
type Row = { symbol: string; contracts: Contract[]; rs: Record<string, number | null>; sector_rs: Record<string, Record<string, number | null>>; rank_change: number | null; delivery: { as_of: string | null; status: string; trend: string; baseline_trend: string; five_vs_prior_15d: number | null; obv: string }; seasonality: { month: number; mean_pct?: number; median_pct?: number; win_pct?: number; years?: number; last_year?: number }; gcd: { as_of: string | null; status: string; stored_count: number; cycles: { direction: string; state: string; anchor_date: string; validation: string }[] } };
type Data = { status: string; as_of?: string; expected_session?: string; calendar_note?: string; rows: Row[]; scope?: string; options_scope?: string; reason?: string };
type Option = { expiry: string; strike: number; option_type: string; oi: number; oi_change: number | null; volume: number | null; close: number | null };
type Options = { symbol: string; as_of: string; prior_session: string; rows: Option[] };
const groups: Record<string, string> = { LONG_BUILDUP: "Long buildup", SHORT_BUILDUP: "Short buildup", SHORT_COVERING: "Short covering", LONG_UNWINDING: "Long unwinding", MIXED: "Mixed", PENDING: "Pending" };
const fmt = (n?: number | null, suffix = "") => n == null ? "Pending" : `${n > 0 ? "+" : ""}${Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 })}${suffix}`;
const color = (n?: number | null) => n == null || n === 0 ? "var(--text-secondary)" : n > 0 ? "var(--accent-up-text)" : "var(--down-text)";
const field = "min-h-11 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-offset-2";
const panel = "rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4";

export function FnoActivityTracker() {
  const [data, setData] = useState<Data | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [window, setWindow] = useState("5");
  const [search, setSearch] = useState("");
  const [group, setGroup] = useState("ALL");
  const [sector, setSector] = useState("ALL");
  const [expiry, setExpiry] = useState("FRONT");
  const [layout, setLayout] = useState("list");
  const [sort, setSort] = useState("symbol");
  const [symbol, setSymbol] = useState("");
  const [options, setOptions] = useState<Options | null>(null);
  const [optionFailed, setOptionFailed] = useState(false);
  const [optionExpiry, setOptionExpiry] = useState("ALL");
  const [optionSort, setOptionSort] = useState("oi");
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false); setData(null);
    apiFetch<Data>("/api/home/fno-tracker", { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(60000)]) }).then(value => {
      if (!controller.signal.aborted) { setData(value); setSymbol(old => value.rows.some(r => r.symbol === old) ? old : value.rows[0]?.symbol || ""); }
    }).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [reload]);
  useEffect(() => {
    if (!symbol || !data?.as_of) return;
    const controller = new AbortController();
    setOptions(null); setOptionFailed(false); setOptionExpiry("ALL");
    apiFetch<Options>(`/api/home/fno-tracker/options?symbol=${encodeURIComponent(symbol)}&session=${data.as_of}`, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]) }).then(value => { if (!controller.signal.aborted) setOptions(value); }).catch(() => { if (!controller.signal.aborted) setOptionFailed(true); });
    return () => controller.abort();
  }, [symbol, data?.as_of, reload]);
  const contract = (r: Row) => expiry === "FRONT" ? r.contracts[0] : r.contracts.find(c => c.expiry === expiry);
  const view = (r: Row) => contract(r)?.windows[window];
  const all = data?.rows || [];
  const sectors = [...new Set(all.flatMap(r => Object.keys(r.sector_rs)))].sort();
  const expiries = [...new Set(all.flatMap(r => r.contracts.map(c => c.expiry)))].sort();
  const ranks = [...all].filter(r => r.rs[window] != null).sort((a, b) => (b.rs[window] ?? 0) - (a.rs[window] ?? 0) || a.symbol.localeCompare(b.symbol));
  const shown = all.filter(r => r.symbol.includes(search.trim().toUpperCase()) && (sector === "ALL" || sector in r.sector_rs) && (group === "ALL" || (view(r)?.group || "PENDING") === group)).sort((a, b) => {
    const av = sort === "rs" ? a.rs[window] : sort === "oi" ? view(a)?.oi_change_pct : null;
    const bv = sort === "rs" ? b.rs[window] : sort === "oi" ? view(b)?.oi_change_pct : null;
    return sort === "symbol" ? a.symbol.localeCompare(b.symbol) : av == null ? bv == null ? a.symbol.localeCompare(b.symbol) : 1 : bv == null ? -1 : bv - av || a.symbol.localeCompare(b.symbol);
  });
  const selected = all.find(r => r.symbol === symbol);
  const optionRows = (options?.rows || []).filter(r => optionExpiry === "ALL" || r.expiry === optionExpiry).sort((a,b) => optionSort === "strike" ? a.expiry.localeCompare(b.expiry) || Number(a.strike)-Number(b.strike) || a.option_type.localeCompare(b.option_type) : optionSort === "change" ? Math.abs(Number(b.oi_change ?? 0))-Math.abs(Number(a.oi_change ?? 0)) : Number(b.oi)-Number(a.oi));
  return <section aria-labelledby="activity-title" className="space-y-5 rounded-2xl bg-[var(--surface-2)] p-4 text-[var(--text-primary)] md:p-6">
    <div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-widest text-[var(--text-secondary)]">Completed-session research</p><h2 id="activity-title" className="mt-1 text-2xl font-bold">F&O activity tracker</h2><p className="mt-2 text-sm">Find sustained positioning, then inspect strength and expiry / strike evidence.</p></div><button className={field} onClick={() => setReload(n => n + 1)}>Refresh data</button></div>
    {failed ? <p role="alert">Tracker could not load. Use Refresh data to try again; existing F&O sections remain available below.</p> : !data ? <p role="status">Loading completed futures and confirmations…</p> : <>
      <p className="text-sm" role="status">Reference: <strong>{data.as_of || "Pending"}</strong> · {all.length} stocks · {all.reduce((n,r) => n+r.contracts.length,0)} expiry contracts{data.status !== "READY" && ` · ${data.status.replaceAll("_", " ")} · Expected ${data.expected_session || "Pending"}`}</p>
      {data.reason && <p>{data.reason}</p>}{data.calendar_note && <p>{data.calendar_note}</p>}
      <p className="text-xs leading-5">{data.scope} Large percentages may start from small OI bases. Expiries are compared separately; OI does not identify institutional buying.</p>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <label className="text-sm">Window<select className={`${field} mt-1 w-full`} value={window} onChange={e => setWindow(e.target.value)}><option value="5">5 trading sessions</option><option value="10">10 trading sessions</option><option value="20">20 trading sessions</option></select></label>
        <label className="text-sm">Stock<input className={`${field} mt-1 w-full`} value={search} placeholder="Search symbol" onChange={e => setSearch(e.target.value)} /></label>
        <label className="text-sm">Expiry<select className={`${field} mt-1 w-full`} value={expiry} onChange={e => setExpiry(e.target.value)}><option value="FRONT">Nearest per stock</option>{expiries.map(e => <option key={e}>{e}</option>)}</select></label>
        <label className="text-sm">Activity<select className={`${field} mt-1 w-full`} value={group} onChange={e => setGroup(e.target.value)}><option value="ALL">All activity</option>{Object.entries(groups).map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></label>
        <label className="text-sm">Sector<select className={`${field} mt-1 w-full`} value={sector} onChange={e => setSector(e.target.value)}><option value="ALL">All / unmapped</option>{sectors.map(s => <option key={s}>{s}</option>)}</select></label>
        <label className="text-sm">Sort<select className={`${field} mt-1 w-full`} value={sort} onChange={e => setSort(e.target.value)}><option value="symbol">Stock A–Z</option><option value="rs">vs Nifty: highest first</option><option value="oi">OI change: highest first</option></select></label>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm"><p>{shown.length} of {all.length} stocks shown · Select a tile for full details</p><button className={field} onClick={() => { setSearch(""); setGroup("ALL"); setSector("ALL"); setExpiry("FRONT"); setSort("symbol"); }}>Reset filters</button></div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Tracker display">{["list", "heatmap"].map(value => <button key={value} className={field} aria-pressed={layout === value} onClick={() => setLayout(value)}>{value === "list" ? "All-stock list" : "Heatmap"}</button>)}</div><p className="text-xs">Green = rising futures price; red = falling price. Labels distinguish buildup from covering / unwinding. Grey = mixed or Pending.</p>
      <div hidden={layout !== "heatmap"}><div className="grid max-h-[600px] grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-7" role="group" aria-label="Futures activity heatmap">
        {shown.map(r => { const v = view(r); const price = v?.price_change_pct; const tint = price == null || price === 0 ? "var(--surface)" : price > 0 ? "color-mix(in srgb, var(--accent-up-text) 14%, var(--surface))" : "color-mix(in srgb, var(--down-text) 14%, var(--surface))"; return <button key={r.symbol} aria-pressed={symbol === r.symbol} onClick={() => setSymbol(r.symbol)} className="min-h-28 rounded-lg border p-3 text-left focus-visible:outline-2 focus-visible:outline-offset-2" style={{ background: tint, borderColor: symbol === r.symbol ? "var(--text-primary)" : "var(--border)", borderWidth: symbol === r.symbol ? 2 : 1 }}><span className="block font-bold">{r.symbol}</span><span className="mt-1 block text-xs">{groups[v?.group || "PENDING"]}</span><span className="mt-1 block text-xs" style={{ color: color(price) }}>P {fmt(price, "%")} · OI {fmt(v?.oi_change_pct, "%")}</span><span className="mt-1 block text-xs">vs Nifty {fmt(r.rs[window], "pp")}</span></button>; })}
      </div></div>
      {layout === "list" && <div className="max-h-[640px] overflow-auto" tabIndex={0} role="region" aria-label="All F&O stocks"><table className="w-full min-w-[850px] text-left text-sm"><thead className="sticky top-0 bg-[var(--surface)]"><tr>{["Stock", "Expiry", `${window}D activity`, "Price %", "OI %", "vs Nifty pp", "F&O RS rank", "Matching sessions"].map(h => <th className="px-3 py-3" key={h}>{h}</th>)}</tr></thead><tbody>{shown.map(r => {const c=contract(r); const v=view(r);return <tr key={r.symbol} className="border-t border-[var(--border)]" style={{background: symbol===r.symbol ? "var(--surface-2)" : "var(--surface)"}}><td className="px-3 py-2"><button className="min-h-11 font-bold underline focus-visible:outline-2" onClick={() => setSymbol(r.symbol)}>{r.symbol}</button></td><td className="px-3 py-2">{c?.expiry || "Pending"}{c?.rollover_watch && <span className="block text-xs">Rollover watch</span>}</td><td className="px-3 py-2">{groups[v?.group || "PENDING"]}</td><td className="px-3 py-2" style={{color:color(v?.price_change_pct)}}>{fmt(v?.price_change_pct)}</td><td className="px-3 py-2">{fmt(v?.oi_change_pct)}</td><td className="px-3 py-2" style={{color:color(r.rs[window])}}>{fmt(r.rs[window])}</td><td className="px-3 py-2">{r.rs[window] == null ? "Pending" : `${ranks.findIndex(a=>a.symbol===r.symbol)+1}/${ranks.length}`}</td><td className="px-3 py-2">{v?.group ? `${v.counts?.[v.group] || 0}/${window}` : "Pending"}</td></tr>;})}</tbody></table></div>}
      {!shown.length && <p>No stocks match these filters. Try another expiry or reset filters.</p>}
      {selected && <div className="space-y-4 border-t border-[var(--border)] pt-5" aria-label={`${symbol} evidence`}>
        <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="text-xl font-bold">{symbol} · evidence</h3><Link className="underline" href={`/research/stock-profile/${encodeURIComponent(symbol)}`}>Open full research →</Link></div>
        <div className="grid gap-4 lg:grid-cols-2"><div className={panel}><h4 className="font-bold">All futures expiries · {data.as_of}</h4><div className="mt-3 overflow-x-auto"><table className="w-full min-w-[500px] text-left text-sm"><thead><tr>{["Expiry", `${window}D activity`, "Price", "OI", "Sessions"].map(h => <th className="pb-3 pr-3" key={h}>{h}</th>)}</tr></thead><tbody>{selected.contracts.map(c => { const v = c.windows[window]; return <tr className="border-t border-[var(--border)]" key={c.expiry}><td className="py-3 pr-3">{c.expiry}{c.rollover_watch && <span className="block text-xs">Rollover watch</span>}</td><td className="pr-3">{groups[v.group || "PENDING"]}<span className="block text-xs">{v.last_three?.map(x => groups[x]).join(" → ") || v.reason}</span></td><td className="pr-3">{fmt(v.price_change_pct,"%")}</td><td className="pr-3">{fmt(v.oi_change_pct,"%")}</td><td>{v.group ? `${v.counts?.[v.group] || 0}/${window}` : "Pending"}</td></tr>; })}</tbody></table></div></div>
          <div className={panel}><h4 className="font-bold">Relative strength · same completed sessions</h4><p className="mt-3">F&O rank: {selected.rs[window] == null ? "Pending" : `${ranks.findIndex(r => r.symbol === symbol)+1} / ${ranks.length}`} · {window}D vs Nifty</p><div className="mt-3 overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr><th className="pb-2">Benchmark</th>{[1,5,10,15,20].map(n => <th className="pb-2 pl-2" key={n}>{n}D</th>)}</tr></thead><tbody>{[["Nifty",selected.rs], ...Object.entries(selected.sector_rs)].map(([name,values]) => <tr key={String(name)} className="border-t border-[var(--border)]"><td className="py-3">{String(name)}</td>{[1,5,10,15,20].map(n => <td className="pl-2" key={n} style={{color:color((values as Record<string,number|null>)[n])}}>{fmt((values as Record<string,number|null>)[n])}</td>)}</tr>)}</tbody></table></div>{!Object.keys(selected.sector_rs).length && <p className="mt-2 text-sm">Sector membership Pending.</p>}<p className="mt-3 text-xs">Values are percentage points: stock return minus benchmark return. 5D rank change vs previous close: {fmt(selected.rank_change)}. This is not a change since a Telegram message.</p></div>
          <div className={panel}><h4 className="font-bold">Delivery, OBV & seasonality</h4><p className="mt-3 text-sm">Delivery through {selected.delivery.as_of || "Pending"} · {selected.delivery.status}</p><p className="mt-2">5D vs prior 15D: {selected.delivery.trend} · {fmt(selected.delivery.five_vs_prior_15d,"×")}</p><p className="mt-2">5D vs own 20D trend: {selected.delivery.baseline_trend} · OBV {selected.delivery.obv || "Pending"}</p><p className="mt-3 text-sm">Month {selected.seasonality.month} history: mean {fmt(selected.seasonality.mean_pct,"%")} · median {fmt(selected.seasonality.median_pct,"%")} · positive {fmt(selected.seasonality.win_pct,"%")} · {selected.seasonality.years ?? "Pending"} years; latest {selected.seasonality.last_year ?? "Pending"}.</p><p className="mt-2 text-xs">Current month excluded. Delivery and monthly history are separate from live derivatives activity.</p></div>
          <div className={panel}><h4 className="font-bold">GCD calendar · {selected.gcd.as_of || "Pending"}</h4><p className="mt-2 text-xs">{selected.gcd.stored_count} stored cycles. Only date-verified upcoming / active windows shown.</p>{selected.gcd.cycles.length ? <ul className="mt-3 max-h-48 space-y-3 overflow-y-auto">{selected.gcd.cycles.map((c,i) => <li className="border-t border-[var(--border)] pt-2" key={`${c.anchor_date}-${i}`}><strong>{c.direction} · {c.state}</strong><p className="text-sm">{c.anchor_date} · {c.validation || "Pending validation"}</p></li>)}</ul> : <p className="mt-3">{selected.gcd.stored_count ? "Current cycle window not date-verified." : "No stored candidate for this reference."}</p>}</div>
        </div>
        <div className={panel}><h4 className="text-lg font-bold">{symbol} · expiry & strike watch</h4><p className="mt-2 text-sm">{data.options_scope} Bid/ask, IV and lot-size normalisation remain Pending.</p>{optionFailed ? <p className="mt-3" role="alert">Option archive could not load. Select another stock or refresh data.</p> : !options ? <p className="mt-3" role="status">Loading dated option records…</p> : <><p className="mt-3 text-sm">{options.as_of} vs {options.prior_session || "Pending"} · {optionRows.length} / {options.rows.length} rows</p><div className="mt-3 flex flex-wrap gap-3"><label>Expiry <select className={field} value={optionExpiry} onChange={e => setOptionExpiry(e.target.value)}><option value="ALL">All expiries</option>{[...new Set(options.rows.map(r => r.expiry))].sort().map(e => <option key={e}>{e}</option>)}</select></label><label>Sort <select className={field} value={optionSort} onChange={e => setOptionSort(e.target.value)}><option value="oi">Largest existing OI</option><option value="change">Largest absolute OI change</option><option value="strike">Expiry / strike</option></select></label></div><div className="mt-4 max-h-96 overflow-auto" tabIndex={0} role="region" aria-label="Option strike activity"><table className="w-full min-w-[680px] text-left text-sm"><thead><tr>{["Expiry","Strike / side","OI units","Change units","Volume*","Close premium"].map(h => <th className="pb-3 pr-3" key={h}>{h}</th>)}</tr></thead><tbody>{optionRows.map(r => <tr className="border-t border-[var(--border)]" key={`${r.expiry}-${r.strike}-${r.option_type}`}><td className="py-3 pr-3">{r.expiry}</td><td className="pr-3">{r.strike} {r.option_type}</td><td className="pr-3">{Number(r.oi).toLocaleString("en-IN")}</td><td className="pr-3">{fmt(r.oi_change)}</td><td className="pr-3">{r.volume ?? "Pending"}</td><td>{r.close ?? "Pending"}</td></tr>)}</tbody></table></div>{!optionRows.length && <p className="mt-3">No option rows available for this selection.</p>}<p className="mt-3 text-xs">*Volume in stored source units. OI is not a buy/sell signal; option strategies and hedges can affect these figures.</p></>}</div>
      </div>}
    </>}
  </section>;
}
