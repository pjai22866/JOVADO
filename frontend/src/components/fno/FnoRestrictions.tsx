"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { researchFnoHref } from "@/lib/fno-workspace";

export type RestrictionRow = { symbol: string; ban_status: string; watch: string; utilization_pct?: number; previous_utilization_pct?: number; change_pp?: number; distance_to_threshold_pp?: number };
type Restrictions = { status: string; effective_date?: string; reference_date?: string; prior_date?: string; retrieved_at?: string; refreshing?: boolean; reason?: string; warnings?: string[]; rows: RestrictionRow[]; sources?: Record<string, {url:string;sha256:string}>; next_check_seconds?:number };
const number = (value?: number) => value == null ? "—" : value.toFixed(2);

export function useFnoRestrictions() {
  const [data, setData] = useState<Restrictions | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    const read = async () => {
      if (busy || document.hidden) return;
      busy = true;
      try { const value = await apiFetch<Restrictions>("/api/home/fno-restrictions", {signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])}); if (!controller.signal.aborted) setData(value); }
      catch { if (!controller.signal.aborted) setData(null); }
      finally { busy = false; }
    };
    void read(); const timer = setInterval(read, 15000);
    return () => { controller.abort(); clearInterval(timer); };
  }, []);
  return data;
}

export function RestrictionBadge({row}: {row?: RestrictionRow}) {
  return <span className="text-xs font-semibold" style={{color: row?.ban_status === "IN_BAN" ? "var(--down-text)" : "var(--text-secondary)"}}>{row?.ban_status === "IN_BAN" ? "In F&O ban" : row?.ban_status === "NOT_IN_BAN" ? "Not on dated ban list" : "Ban status unknown"}</span>;
}

export function FnoRestrictionsPanel({symbol, compact = false}: {symbol?: string; compact?: boolean}) {
  const data = useFnoRestrictions();
  const [view, setView] = useState("IN_BAN");
  const rows = data?.rows || [];
  const selected = symbol ? rows.filter(row => row.symbol === symbol) : rows.filter(row => view === "ALL" || (view === "IN_BAN" ? row.ban_status === "IN_BAN" : row.watch === view));
  const style = {color:"var(--text-primary)",backgroundColor:"var(--surface)",borderColor:"var(--border)"};
  return <section className="rounded-2xl border p-5" style={style} aria-label={symbol ? `${symbol} current F&O restriction` : "Official F&O ban and MWPL watch"}>
    <h2 className="text-lg font-semibold">{symbol ? `${symbol} · current F&O restriction` : "Official ban & MWPL watch"}</h2>
    <p className="mt-2 text-sm leading-6" style={{color:"var(--text-secondary)"}}>Trade date {data?.effective_date || "—"} · {data?.status || "Checking"} · MWPL report {data?.reference_date || "unavailable"}. This dated restriction is separate from the quote or imported Research session.</p>
    {(data?.reason || data?.warnings?.length) ? <p role="status" className="mt-2 text-sm" style={{color:"var(--warning-text)"}}>{data.reason || data.warnings?.join(" · ")}</p> : null}
    {!data && <p role="status" className="mt-2 text-sm">Official status unavailable; do not assume ban clearance.</p>}
    {compact ? <p className="mt-3 text-sm">In ban: {rows.filter(row => row.ban_status === "IN_BAN").map(row => row.symbol).join(", ") || (data?.status === "READY" ? "None" : "Not confirmed")} · <Link className="underline" href="/fno">Open restriction watch</Link></p> : <>
      {!symbol && <div className="mt-4 flex flex-wrap gap-2">{[["IN_BAN","In ban"],["NEAR_ENTRY","Near entry"],["NEAR_EXIT","Near exit"],["ALL","All reported stocks"]].map(([key,label]) => <button key={key} className="min-h-11 rounded-lg border px-3 text-sm" style={{...style,fontWeight:view===key?700:400,borderColor:view===key?"var(--accent-up-text)":"var(--border)"}} aria-pressed={view===key} onClick={()=>setView(key)}>{label} · {rows.filter(row => key === "ALL" || (key === "IN_BAN" ? row.ban_status === "IN_BAN" : row.watch === key)).length}</button>)}</div>}
      <div className="mt-4 max-h-[480px] overflow-auto" tabIndex={0} role="region" aria-label="Official restriction records"><table className="w-full min-w-[640px] text-left text-sm"><thead><tr>{["Stock", "Ban status", "FutEq / MWPL %", "Previous %", "Change pp", "Distance to threshold pp"].map(label=><th className="border-b p-3" style={{borderColor:"var(--border)"}} key={label}>{label}</th>)}</tr></thead><tbody>{selected.map(row=><tr key={row.symbol}><td className="p-3"><Link prefetch={false} className="underline" href={researchFnoHref(row.symbol)}>{row.symbol}</Link></td><td className="p-3"><RestrictionBadge row={row}/></td><td className="p-3 tabular-nums">{number(row.utilization_pct)}</td><td className="p-3 tabular-nums">{number(row.previous_utilization_pct)}</td><td className="p-3 tabular-nums">{number(row.change_pp)}</td><td className="p-3 tabular-nums">{number(row.distance_to_threshold_pp)}</td></tr>)}</tbody></table></div>
      {!selected.length && <p role="status" className="mt-3 text-sm">{symbol ? "No verified restriction record for this symbol." : data?.status === "READY" ? "No stocks match this watch band." : "No confirmed records for this view; source coverage needs review."}</p>}
      <p className="mt-3 text-xs leading-5" style={{color:"var(--text-secondary)"}}>Watch bands: not in ban and utilization ≥90% → near entry; in ban and utilization ≤85% → near exit. Distance uses 95% entry / 80% exit. These are proximity filters, not forecasts. Official membership determines ban status. Previous report: {data?.prior_date || "unavailable"}.</p>
      <details className="mt-3 text-xs"><summary className="cursor-pointer py-2">Source & refresh details</summary><p>Retrieved: {data?.retrieved_at || "—"} · {data?.refreshing ? "Refreshing" : "Bounded automatic check every 15 minutes while JOVADO is running"} · Next check in {data?.next_check_seconds ?? "—"}s</p>{Object.entries(data?.sources || {}).map(([name,source])=><p key={name} className="mt-2 break-all"><a className="underline" href={source.url} target="_blank" rel="noreferrer">Official {name}</a> · SHA256 {source.sha256}</p>)}</details>
    </>}
  </section>;
}
