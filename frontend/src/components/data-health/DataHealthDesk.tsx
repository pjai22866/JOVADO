"use client";
import { FnoRestrictionsPanel } from "@/components/fno/FnoRestrictions";

import { useCallback, useEffect, useState } from "react";
import { ApiError, getDataHealth, getLatestCashData } from "@/lib/api";
import { formatDisplayDate } from "@/lib/date-format";
import type { DataHealthResponse, DataHealthStatus, LatestCashDataResponse } from "@/types/data-health";

function displayDate(value: string | null | undefined): string {
  if (!value) return "—";
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (match) return `${match[3]}-${match[2]}-${match[1].slice(-2)}`;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" }).format(parsed);
}

function statusStyle(status: DataHealthStatus | string): { color: string; background: string; label: string } {
  if (["READY", "PASS"].includes(status)) return { color: "var(--accent-up-text)", background: "var(--accent-dim)", label: status === "PASS" ? "Verified" : "Ready" };
  if (["STALE", "FAIL", "UNAVAILABLE"].includes(status)) return { color: "var(--down-text)", background: "color-mix(in srgb, var(--down-text) 12%, transparent)", label: status === "STALE" ? "Needs refresh" : status === "FAIL" ? "Check needed" : "Unavailable" };
  return { color: "var(--warning-text)", background: "var(--warning-tint-bg)", label: status === "PENDING" ? "Waiting" : "Review" };
}

function money(value: number | null): string {
  return value === null ? "—" : `₹${value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function volume(value: number | null): string {
  if (value === null) return "—";
  if (value >= 10_000_000) return `${(value / 10_000_000).toFixed(2)}Cr`;
  if (value >= 100_000) return `${(value / 100_000).toFixed(2)}L`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return value.toLocaleString("en-IN");
}

function compactCount(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(value >= 100_000 ? 0 : 1)}K`;
  return value.toLocaleString("en-IN");
}

function StatusPill({ status }: { status: DataHealthStatus | string }) {
  const tone = statusStyle(status);
  return <span className="rounded-full px-2.5 py-1 text-[11px] font-bold uppercase tracking-[.08em]" style={{ color: tone.color, backgroundColor: tone.background }}>{tone.label}</span>;
}

function PlanPill({ status }: { status: "AUTOMATIC" | "OPTIONAL" | "REVIEW" }) {
  const tone = status === "AUTOMATIC"
    ? { color: "var(--accent-up-text)", background: "var(--accent-dim)", label: "Automatic" }
    : status === "OPTIONAL"
      ? { color: "var(--text-secondary)", background: "var(--surface-raised)", label: "Optional" }
      : { color: "var(--warning-text)", background: "var(--warning-tint-bg)", label: "Review source" };
  return <span className="shrink-0 rounded-full px-2.5 py-1 text-[11px] font-bold uppercase tracking-[.08em]" style={{ color: tone.color, backgroundColor: tone.background }}>{tone.label}</span>;
}

export function DataHealthDesk() {
  const [data, setData] = useState<DataHealthResponse | null>(null);
  const [cashData, setCashData] = useState<LatestCashDataResponse | null>(null);
  const [cashQuery, setCashQuery] = useState("");
  const [cashError, setCashError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await getDataHealth();
      setData(response);
      setError(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Data Health could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const initial = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(initial);
  }, [load]);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      getLatestCashData(cashQuery, 100)
        .then((response) => { if (active) { setCashData(response); setCashError(null); } })
        .catch((cause) => { if (active) setCashError(cause instanceof ApiError ? cause.message : "Latest cash data could not be loaded."); });
    }, 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [cashQuery]);

  const overall = data ? statusStyle(data.status) : statusStyle("PENDING");
  return <main className="mx-auto max-w-[1600px] space-y-6 px-4 py-6 md:px-6 md:py-8">
    <FnoRestrictionsPanel />
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div>
        <p className="text-xs font-semibold uppercase tracking-[.16em]" style={{ color: "var(--accent-up-text)" }}>System reliability</p>
        <h1 className="mt-1 font-[family-name:var(--font-heading)] text-3xl font-bold" style={{ color: "var(--text-primary)" }}>Data Health Center</h1>
        <p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>One check for the shared JOVADO master data. Scanner, Research, GCD, Seasonality and Telegram use this same confirmed record.</p>
      </div>
      <button type="button" onClick={() => void load()} disabled={loading} className="min-h-11 rounded-lg border px-4 text-sm font-bold disabled:opacity-60" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{loading ? "Checking…" : "Check again"}</button>
    </header>

    {error ? <section className="rounded-2xl border p-5" style={{ borderColor: "var(--down-text)", background: "color-mix(in srgb, var(--down-text) 8%, var(--surface))" }}><p className="font-semibold" style={{ color: "var(--down-text)" }}>Data health is temporarily unavailable</p><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{error}</p></section> : null}
    {loading && !data ? <div className="h-64 animate-pulse rounded-2xl" style={{ background: "var(--surface)" }} /> : null}
    {data ? <>
      <section className="rounded-2xl border p-5" style={{ borderColor: overall.color, background: overall.background }}>
        <div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[.14em]" style={{ color: overall.color }}>Master data status</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>{data.status === "READY" ? "Confirmed and current" : data.status === "REVIEW" ? "Review needed before treating every output as current" : "Master data unavailable"}</h2><p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>{data.message}</p></div><StatusPill status={data.status === "READY" ? "PASS" : data.status} /></div>
        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Metric label="Expected NSE session" value={displayDate(data.freshness.expected_market_date)} /><Metric label="Local price data" value={displayDate(data.freshness.latest_price_date)} /><Metric label="Last completed refresh" value={displayDate(data.last_completed_refresh?.completed_at ?? data.last_refresh?.completed_at ?? null)} /><Metric label="Pipeline" value={(data.last_refresh?.status ?? "Unavailable").replaceAll("_", " ")} /></div>
      </section>

      <section><div className="mb-3"><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Shared source coverage</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>What every workspace is reading</h2></div><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{data.components.map((component) => <article key={component.key} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", background: "var(--surface)" }}><div className="flex items-start justify-between gap-2"><h3 className="font-semibold" style={{ color: "var(--text-primary)" }}>{component.label}</h3><StatusPill status={component.status} /></div><p className="mt-4 text-lg font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{displayDate(component.as_of)}</p><p className="mt-2 min-h-10 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{component.detail}</p><p className="mt-3 border-t pt-3 text-[11px] leading-4" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>{component.source}</p></article>)}</div></section>

      <section className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
        <div><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Historical coverage</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>How much verified history is available</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>This is the actual master-data range. A newer listing naturally has fewer years than an older stock; it is not shown as a false error.</p></div>
        <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">{(data.history_coverage ?? []).map((coverage) => <article key={coverage.key} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", background: "var(--surface-raised)" }}><div className="flex items-baseline justify-between gap-3"><h3 className="font-semibold" style={{ color: "var(--text-primary)" }}>{coverage.label}</h3><span className="shrink-0 text-sm font-bold tabular-nums" style={{ color: "var(--accent-up-text)" }}>{coverage.years === null ? "—" : `${coverage.years.toFixed(1)}Y`}</span></div><p className="mt-3 text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>{displayDate(coverage.from)} → {displayDate(coverage.to)}</p><div className="mt-3 grid grid-cols-2 gap-2 text-xs"><DataFact label="Symbols" value={compactCount(coverage.symbols)} /><DataFact label="Records" value={compactCount(coverage.rows)} />{coverage.sessions !== null ? <DataFact label="Sessions" value={compactCount(coverage.sessions)} /> : null}</div><p className="mt-3 text-[11px] leading-4" style={{ color: "var(--text-secondary)" }}>{coverage.detail}</p></article>)}</div>
        {data.history_bands ? <div className="mt-4 rounded-xl border p-4" style={{ borderColor: "var(--border)", background: "color-mix(in srgb, var(--accent-dim) 35%, var(--surface-raised))" }}><div className="flex flex-wrap items-baseline justify-between gap-3"><div><h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>Current-stock daily-history depth</h3><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>This explains why GCD may have fewer qualified cycles than total current stocks.</p></div><span className="text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>GCD needs at least 1 year of daily candles, then applies its evidence gate.</span></div><div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">{[["Under 1Y", data.history_bands.under_1y], ["1–3Y", data.history_bands["1_to_3y"]], ["3–5Y", data.history_bands["3_to_5y"]], ["5–7Y", data.history_bands["5_to_7y"]], ["7Y+", data.history_bands["7y_plus"]]].map(([label, value]) => <DataFact key={String(label)} label={String(label)} value={Number(value).toLocaleString("en-IN")} />)}</div></div> : null}
      </section>

      <section className="grid gap-5 xl:grid-cols-2">
        <article className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Gaps and scope</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>What is complete, and what is intentionally limited</h2><div className="mt-4 divide-y" style={{ borderColor: "var(--border)" }}>{(data.gaps ?? []).map((gap) => <div key={gap.key} className="flex flex-wrap items-center justify-between gap-3 py-3"><div><p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{gap.label}</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{gap.detail}</p></div><div className="flex items-center gap-2"><span className="text-sm font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{gap.value}</span><StatusPill status={gap.status} /></div></div>)}</div></article>
        <article className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Date alignment</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>Same-date checks before comparison</h2><div className="mt-4 divide-y" style={{ borderColor: "var(--border)" }}>{(data.alignment ?? []).map((item) => <div key={item.key} className="flex flex-wrap items-center justify-between gap-3 py-3"><div><p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{item.label}</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{displayDate(item.reference)} → {displayDate(item.observed)} · {item.detail}</p></div><StatusPill status={item.status} /></div>)}</div></article>
      </section>

      <section className="grid gap-5 xl:grid-cols-2">
        <article className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
          <p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Output readiness</p>
          <h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>Can each workspace use today&apos;s data?</h2>
          <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Every workspace is checked against the data it actually needs. A Review label explains the limit rather than quietly producing a false current result.</p>
          <div className="mt-4 divide-y" style={{ borderColor: "var(--border)" }}>{(data.output_readiness ?? []).map((item) => <div key={item.key} className="flex flex-wrap items-start justify-between gap-3 py-3"><div className="min-w-0"><p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{item.label}</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}><span className="font-semibold" style={{ color: "var(--text-primary)" }}>Needs: </span>{item.requires}</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{item.detail}</p></div><StatusPill status={item.status} /></div>)}</div>
        </article>
        <article className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
          <p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Data acquisition plan</p>
          <h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>What updates itself, and what would expand coverage</h2>
          <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>This prevents duplicate storage and makes it clear when a new dataset is genuinely needed.</p>
          <div className="mt-4 divide-y" style={{ borderColor: "var(--border)" }}>{(data.acquisition_plan ?? []).map((item) => <div key={item.key} className="flex flex-wrap items-start justify-between gap-3 py-3"><div className="min-w-0"><p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{item.label}</p><p className="mt-1 text-[11px] font-semibold uppercase tracking-[.08em]" style={{ color: "var(--text-secondary)" }}>{item.scope}</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{item.detail}</p></div><PlanPill status={item.status} /></div>)}</div>
        </article>
      </section>

      {data.audit.backup.restore_test && <section className="rounded-2xl border p-5" style={{borderColor:"var(--border)",background:"var(--surface)"}}><h2 className="text-xl font-bold">Last full restore test</h2><p className="mt-2 text-sm" style={{color:"var(--text-secondary)"}}>{data.audit.backup.restore_test.status} · {data.audit.backup.restore_test.price_rows.toLocaleString("en-IN")} daily price rows · SHA {data.audit.backup.restore_test.sha256.slice(0,12)}</p><p className="mt-2 text-sm" style={{color:"var(--text-secondary)"}}>Tested {formatDisplayDate(data.audit.backup.restore_test.checked_at)} in a disposable database; master data unchanged. This proves the tested archive only, not every future backup.</p></section>}
      <section className="grid gap-5 xl:grid-cols-[1.35fr_.65fr]">
        <article className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}><div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Daily reconciliation</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>Automatic safety checks</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>A failing check blocks fresh-only outputs instead of silently presenting old data as today’s result.</p></div><StatusPill status={data.reconciliation.status} /></div><div className="mt-4 divide-y" style={{ borderColor: "var(--border)" }}>{data.reconciliation.checks.map((check) => <div key={check.key} className="flex flex-wrap items-center justify-between gap-3 py-3"><div><p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{check.label}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{check.detail}</p></div><StatusPill status={check.status} /></div>)}</div></article>
        <article className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Audit & recovery</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>Proof and backup</h2><div className="mt-5 space-y-4"><AuditRow label="Latest completed NSE source file" detail={data.audit.raw_file.status === "READY" ? `${displayDate(data.audit.raw_file.market_date)} · Verified checksum · SHA ${data.audit.raw_file.sha256?.slice(0, 10) ?? "—"}` : data.audit.raw_file.reason ?? "Will be saved after the next direct NSE refresh."} status={data.audit.raw_file.status} /><AuditRow label="Database backup" detail={data.audit.backup.status === "READY" ? `${data.audit.backup.latest} · ${data.audit.backup.count} recovery points` : data.audit.backup.reason ?? "Waiting for the next confirmed refresh."} status={data.audit.backup.status} /><p className="rounded-lg p-3 text-xs leading-5" style={{ background: "var(--surface-raised)", color: "var(--text-secondary)" }}>Backups run only after a fully verified daily refresh. The newest valid backup is marked as the recovery point; temporary or stale data is never promoted.</p></div></article>
      </section>

      <section className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
        <div><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Refresh history</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>Last {data.run_history?.length || 0} after-market refreshes</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>A failed or incomplete run remains visible here. JOVADO never silently presents it as a fresh result.</p></div>
        {data.run_history?.length ? <div className="mt-4 overflow-x-auto rounded-xl border" style={{ borderColor: "var(--border)" }}><table className="min-w-[760px] w-full text-left text-sm"><thead style={{ background: "var(--surface-raised)", color: "var(--text-secondary)" }}><tr>{["Market date", "Completed", "Result", "Cash source", "Note"].map((label) => <th key={label} className="px-3 py-3 text-xs font-semibold">{label}</th>)}</tr></thead><tbody>{data.run_history.map((run) => <tr key={run.run_id} className="border-t" style={{ borderColor: "var(--border)" }}><td className="whitespace-nowrap px-3 py-3 font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>{displayDate(run.market_date)}</td><td className="whitespace-nowrap px-3 py-3 text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>{displayDate(run.completed_at)}</td><td className="px-3 py-3"><StatusPill status={run.status === "COMPLETED" ? "PASS" : "REVIEW"} /></td><td className="px-3 py-3 text-xs" style={{ color: "var(--text-secondary)" }}>{run.source}</td><td className="px-3 py-3 text-xs" style={{ color: "var(--text-secondary)" }}>{run.message ?? (run.status === "COMPLETED" ? "Completed without an exception." : run.status === "RUNNING" ? "Processing continues; completion is not yet confirmed." : run.status === "INTERRUPTED" ? "An earlier unfinished run was superseded by a later completed run." : "No successful completion is confirmed for this run.")}</td></tr>)}</tbody></table></div> : <p className="mt-4 rounded-xl border p-4 text-sm" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>The first after-market refresh record will appear here after the next completed run.</p>}
        {data.gcd_history ? <div className="mt-4 rounded-xl border p-4" style={{ borderColor: "var(--border)", background: "var(--surface-raised)" }}><div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[.12em]" style={{ color: "var(--accent-up-text)" }}>GCD historical evidence</p><h3 className="mt-1 font-semibold" style={{ color: "var(--text-primary)" }}>The Radar is not short of data because its candidate list is smaller</h3><p className="mt-1 max-w-4xl text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{data.gcd_history.note}</p></div><StatusPill status={data.gcd_history.processing_error_count === 0 && data.gcd_history.stale_data_count === 0 ? "PASS" : "REVIEW"} /></div><div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-5"><DataFact label="Daily history" value={data.gcd_history.daily_history} /><DataFact label="Analysed" value={`${data.gcd_history.analysed_count.toLocaleString("en-IN")} / ${data.gcd_history.universe_count.toLocaleString("en-IN")}`} /><DataFact label="Qualified cycles" value={data.gcd_history.candidate_count.toLocaleString("en-IN")} /><DataFact label="Need history" value={data.gcd_history.insufficient_history_count.toLocaleString("en-IN")} /><DataFact label="No qualifying window" value={data.gcd_history.no_window_count.toLocaleString("en-IN")} /></div></div> : null}
      </section>

      <section className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
        <div className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-semibold uppercase tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>Master-data viewer</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>Latest Cash &amp; Delivery Data</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>These are the latest imported daily rows in the same master table used by Scanner, Research, GCD and Telegram.</p></div><label className="w-full sm:w-72"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Find symbol</span><input value={cashQuery} onChange={(event) => setCashQuery(event.target.value.toUpperCase())} placeholder="e.g. RELIANCE" className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", background: "var(--input-bg)", color: "var(--text-primary)" }} /></label></div>
        {cashError ? <p className="mt-4 text-sm" style={{ color: "var(--down-text)" }}>{cashError}</p> : null}
        {cashData ? <><div className="mt-4 flex flex-wrap justify-between gap-2 text-xs" style={{ color: "var(--text-secondary)" }}><span>Data as of {displayDate(cashData.as_of)}</span><span>{cashData.message}</span></div>{cashData.available ? <div className="mt-3 max-h-[620px] overflow-auto rounded-xl border" style={{ borderColor: "var(--border)" }}><table className="min-w-[780px] w-full text-left text-sm"><thead className="sticky top-0" style={{ background: "var(--surface-raised)", color: "var(--text-secondary)" }}><tr>{["Symbol", "Open", "High", "Low", "Close", "Volume", "Delivery"].map((label) => <th key={label} className="whitespace-nowrap px-3 py-3 text-xs font-semibold">{label}</th>)}</tr></thead><tbody>{cashData.rows.map((row) => <tr key={row.symbol} className="border-t" style={{ borderColor: "var(--border)" }}><td className="px-3 py-3 font-bold" style={{ color: "var(--accent-up-text)" }}>{row.symbol}</td><td className="px-3 py-3 tabular-nums">{money(row.open)}</td><td className="px-3 py-3 tabular-nums">{money(row.high)}</td><td className="px-3 py-3 tabular-nums">{money(row.low)}</td><td className="px-3 py-3 font-semibold tabular-nums">{money(row.close)}</td><td className="px-3 py-3 tabular-nums">{volume(row.volume)}</td><td className="px-3 py-3 tabular-nums">{row.delivery_pct === null ? "—" : `${row.delivery_pct.toFixed(1)}%`}</td></tr>)}</tbody></table></div> : <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>{cashData.message}</p>}</> : <div className="mt-4 h-28 animate-pulse rounded-xl" style={{ background: "var(--surface-raised)" }} />}
      </section>
    </> : null}
  </main>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="rounded-xl border px-3 py-3" style={{ borderColor: "color-mix(in srgb, var(--accent-up-text) 22%, var(--border))", background: "color-mix(in srgb, var(--surface) 86%, transparent)" }}><p className="text-[11px] font-semibold uppercase tracking-[.1em]" style={{ color: "var(--text-secondary)" }}>{label}</p><p className="mt-1 text-sm font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{value}</p></div>;
}

function DataFact({ label, value }: { label: string; value: string }) {
  return <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)", background: "var(--surface)" }}><p className="text-[10px] font-semibold uppercase tracking-[.08em]" style={{ color: "var(--text-secondary)" }}>{label}</p><p className="mt-1 break-words text-xs font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{value}</p></div>;
}

function AuditRow({ label, detail, status }: { label: string; detail: string; status: DataHealthStatus | string }) {
  return <div className="flex items-start justify-between gap-3"><div><p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{label}</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{detail}</p></div><StatusPill status={status} /></div>;
}
