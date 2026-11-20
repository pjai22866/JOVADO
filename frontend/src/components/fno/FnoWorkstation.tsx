"use client";

import Link from "next/link";
import { FnoActivityTracker } from "./FnoActivityTracker";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { usableHomeLive, type CurrentFuture, type FnoLive } from "@/lib/home-live";
import { HomeOptions, type OptionRow } from "@/components/HomeOptions";
import { FoDataTab } from "@/components/stock-profile/fo/FoDataTab";
import { GlassCard } from "@/components/ui/GlassCard";
import { FnoRestrictionsPanel } from "./FnoRestrictions";
import { defaultWorkspaceFilters, filterFutures, POSITION_GROUPS, positionLabel, researchFnoHref, type WorkspaceFilters } from "@/lib/fno-workspace";

type Closing = { fno?: CurrentFuture[]; closing_options?: OptionRow[] };
const format = (value?: number | null) => value == null ? "—" : value.toLocaleString("en-IN", { maximumFractionDigits: 3 });
const style = { backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text-primary)" };

export function FnoWorkstation() {
  const [section, setSection] = useState("activity");
  const [mode, setMode] = useState<"current" | "closing" | null>(null);
  const [live, setLive] = useState<FnoLive | null>(null);
  const [closing, setClosing] = useState<Closing | null>(null);
  const [failed, setFailed] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [filters, setFilters] = useState<WorkspaceFilters>(defaultWorkspaceFilters);
  const changeFilter = <K extends keyof WorkspaceFilters>(key: K, value: WorkspaceFilters[K]) => setFilters(previous => ({ ...previous, [key]: value }));
  const [draft, setDraft] = useState("RELIANCE");
  const [symbol, setSymbol] = useState("RELIANCE");
  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    const refresh = async () => {
      if (busy || document.hidden) return;
      busy = true;
      try {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
        if (mode === "closing") {
          const value = await apiFetch<Closing>("/api/home/overview", { signal });
          if (controller.signal.aborted) return;
          setClosing(value);
        } else {
          const value = await apiFetch<FnoLive>("/api/home/fno-live", { signal });
          if (controller.signal.aborted) return;
          setLive(value);
          if (mode === null) {
            if (typeof value.is_market_open === "boolean") {
              setMode(selected => selected ?? (value.is_market_open ? "current" : "closing"));
            }
          }
        }
        setFailed(false);
      } catch { if (!controller.signal.aborted) setFailed(true); }
      finally { busy = false; }
    };
    void refresh();
    const timer = setInterval(() => { setNow(Date.now()); void refresh(); }, mode === "closing" ? 60000 : 15000);
    const visible = () => { if (!document.hidden) void refresh(); };
    document.addEventListener("visibilitychange", visible);
    return () => { controller.abort(); clearInterval(timer); document.removeEventListener("visibilitychange", visible); };
  }, [mode]);
  const ready = !failed && (mode === "current" ? usableHomeLive(live, false, now) : closing !== null);
  const rows = ready ? (mode === "current" ? live?.rows : closing?.fno) || [] : [];
  const filtered = filterFutures(rows, filters);
  const expiries = [...new Set(rows.map(row => row.expiry).filter(Boolean))].sort();
  const groups = [...POSITION_GROUPS, ...new Set(rows.map(row => row.group).filter(group => !POSITION_GROUPS.includes(group)))];
  return <main className="mx-auto max-w-[1800px] space-y-6 px-4 py-6 md:px-6">
    <header style={{ color: "var(--text-primary)" }}>
      <p className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--accent-up-text)" }}>Futures & options</p>
      <h1 className="mt-2 text-3xl font-bold">F&O workstation</h1>
      <p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Review positioning, expiry and option OI. Home summaries and Research detail use the same data sources and calculation rules for the selected session.</p>
    </header>
    <nav aria-label="F&O sections" className="flex flex-wrap gap-2 border-b pb-4" style={{ borderColor: "var(--border)" }}>{[["activity", "Activity tracker"], ["positioning", "Live / closing positioning"], ["restrictions", "Ban & MWPL"], ["research", "Options & research"]].map(([key, label]) => <button key={key} aria-pressed={section === key} className="min-h-11 rounded-lg border px-4 py-2 font-semibold focus-visible:outline-2 focus-visible:outline-offset-2" style={{ ...style, color: section === key ? "var(--accent-up-text)" : "var(--text-secondary)", borderColor: section === key ? "var(--accent-up-text)" : "var(--border)" }} onClick={() => setSection(key)}>{label}</button>)}</nav>
    <div hidden={section !== "activity"}><FnoActivityTracker /></div>
    <div hidden={section !== "positioning"}><GlassCard>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div><h2 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Stock futures positioning</h2>
          <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>Compare the same expiry with its previous session. Current quotes and imported closing records have different observation times.</p></div>
        <label className="text-sm" style={{ color: "var(--text-secondary)" }}>Observation
          <select className="ml-3 min-h-11 max-w-full rounded-lg border px-3" style={style} value={mode ?? ""} onChange={event => { setMode(event.target.value as "current" | "closing"); setFilters(defaultWorkspaceFilters); setFailed(false); setLive(null); setClosing(null); }}>
            {mode === null && <option value="" disabled>Checking NSE session…</option>}
            <option value="closing">Imported closing session</option><option value="current">Current session</option>
          </select>
        </label>
      </div>
      <fieldset className="mt-5">
        <legend className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>Positioning</legend>
        <div className="mt-2 flex flex-wrap gap-2">{["ALL", ...groups].map(group => <button key={group} type="button" aria-pressed={filters.group === group} onClick={() => changeFilter("group", group)} className="min-h-11 rounded-lg border px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-2" style={{ ...style, borderColor: filters.group === group ? "var(--accent-up-text)" : "var(--border)", fontWeight: filters.group === group ? 700 : 400 }}>
          {positionLabel(group)} <span className="ml-2 tabular-nums">{ready ? group === "ALL" ? rows.length : rows.filter(row => row.group === group).length : "—"}</span>
        </button>)}</div>
      </fieldset>
      <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4" style={{ color: "var(--text-secondary)" }}>
        <label className="text-sm">Stock symbol<input className="mt-2 min-h-11 w-full rounded-lg border px-3" style={style} value={filters.search} onChange={event => changeFilter("search", event.target.value)} placeholder="Search e.g. RELIANCE" /></label>
        <label className="text-sm">Expiry<select className="mt-2 min-h-11 w-full rounded-lg border px-3" style={style} value={filters.expiry} onChange={event => changeFilter("expiry", event.target.value)}><option value="ALL">All available expiries</option>{expiries.map(expiry => <option key={expiry} value={expiry}>{expiry}</option>)}{filters.expiry !== "ALL" && !expiries.includes(filters.expiry) && <option value={filters.expiry}>{filters.expiry} (no records)</option>}</select></label>
        <label className="text-sm">Review priority<select className="mt-2 min-h-11 w-full rounded-lg border px-3" style={style} value={filters.priority} onChange={event => changeFilter("priority", event.target.value)}>{[["ALL", "All priorities"], ["REVIEW_FIRST", "Review first"], ["WATCH", "Watch"], ["CAUTION", "Caution"], ["UNAVAILABLE", "Not assessed"]].map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="text-sm">Sort by<select className="mt-2 min-h-11 w-full rounded-lg border px-3" style={style} value={filters.sort} onChange={event => changeFilter("sort", event.target.value)}><option value="symbol">Stock A–Z</option><option value="price">Price change: highest first</option><option value="oi">OI change: highest first</option><option value="priority">Review priority</option></select></label>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm" style={{ color: "var(--text-secondary)" }}>
        <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={filters.rollover} onChange={event => changeFilter("rollover", event.target.checked)} />Rollover window only</label>
        <p role="status" aria-live="polite">{ready ? `${filtered.length} of ${rows.length} contracts shown` : "Awaiting snapshot"}</p>
        <button type="button" className="min-h-11 rounded-lg border px-4" style={style} onClick={() => setFilters(defaultWorkspaceFilters)}>Reset filters</button>
      </div>
      <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>Position counts cover the selected observation before filters. Expiry filters only available contracts. Review priority is analysis context; check the separately dated official restriction panel below.</p>
      <div className="mt-4 max-h-[640px] overflow-auto" tabIndex={0} role="region" aria-label="Stock futures positioning table">
        <table className="w-full min-w-[760px] text-left text-sm" style={{ color: "var(--text-primary)" }}>
          <thead className="sticky top-0" style={style}><tr>{["Stock / Research", "Expiry", "Session", "Quote time (IST)", "Previous session", "Price Δ %", "OI Δ %", "Positioning", "Review priority"].map(label => <th key={label} className="border-b px-3 py-3" style={{ borderColor: "var(--border)" }}>{label}</th>)}</tr></thead>
          <tbody>{filtered.map(row => <tr key={`${row.symbol}-${row.expiry}`}>
            <td className="px-3 py-3"><Link prefetch={false} className="inline-flex min-h-11 items-center underline" href={researchFnoHref(row.symbol)} aria-label={`Open ${row.symbol} F&O in Research`}>{row.symbol}</Link><button type="button" className="block min-h-11 text-xs underline" style={{ color: "var(--text-secondary)" }} onClick={() => { setSymbol(row.symbol); setDraft(row.symbol); setSection("research"); setTimeout(() => document.getElementById("research-fno-title")?.scrollIntoView({ block: "start" }), 0); }}>Preview below</button></td>
            <td className="px-3 py-3">{row.expiry || "—"}</td><td className="px-3 py-3">{row.as_of || "—"}</td><td className="px-3 py-3">{mode === "current" && row.quote_as_of && Number.isFinite(Date.parse(row.quote_as_of)) ? new Date(row.quote_as_of).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" }) : "—"}</td><td className="px-3 py-3">{row.previous_session || "—"}</td>
            <td className="px-3 py-3 tabular-nums">{format(row.price_change_pct)}</td><td className="px-3 py-3 tabular-nums">{format(row.oi_change_pct)}</td>
            <td className="px-3 py-3">{positionLabel(row.group)}{row.rollover_window && <small className="block">Rollover window</small>}</td>
            <td className="px-3 py-3"><span>{row.priority?.label || "Not assessed"}</span>{!!row.priority?.reasons?.length && <details className="mt-2"><summary className="cursor-pointer">Why this priority?</summary><ul className="mt-2 list-disc space-y-1 pl-4">{row.priority.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul></details>}</td>
          </tr>)}</tbody>
        </table>
      </div>
      {!filtered.length && <p role="status" className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>{failed ? "Refresh failed. Check Data Health; retained values are not shown as current." : ready ? "No verified records match this view." : "Waiting for a usable snapshot. Current data is unavailable outside the market session."}</p>}
    </GlassCard></div>
    <div hidden={section !== "restrictions"}><FnoRestrictionsPanel /></div>
    <div hidden={section !== "research"} className="space-y-5">
    {mode === "current" || ready ? <HomeOptions key={mode} closing={mode === "closing" ? closing?.closing_options || [] : null} /> : null}
    <section className="space-y-5" aria-labelledby="research-fno-title">
      <GlassCard>
        <h2 id="research-fno-title" className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Research F&O detail</h2>
        <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>The same imported-session cards, expiry table, PCR, Max Pain and history shown in stock Research. Live index chains above remain separately dated.</p>
        <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); if (/^[A-Z0-9&._-]{1,30}$/.test(draft.trim().toUpperCase())) setSymbol(draft.trim().toUpperCase()); }}>
          <label className="text-sm" style={{ color: "var(--text-secondary)" }}>Research symbol<input required pattern="[A-Za-z0-9&._-]{1,30}" className="mt-2 block min-h-11 rounded-lg border px-3" style={style} value={draft} onChange={event => setDraft(event.target.value)} /></label>
          <button className="min-h-11 rounded-lg border px-4 font-semibold" style={style} type="submit">Open detail</button>
          <Link className="min-h-11 px-3 py-3 text-sm underline" style={{ color: "var(--accent-up-text)" }} href={researchFnoHref(symbol)}>Open {symbol} in Research ↗</Link>
        </form>
      </GlassCard>
      <FoDataTab key={symbol} symbol={symbol} />
    </section></div>
  </main>;
}
