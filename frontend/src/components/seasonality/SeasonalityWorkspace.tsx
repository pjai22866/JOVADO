"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ApiError, getSeasonalityWorkspace } from "@/lib/api";
import type { SeasonalityDirection, SeasonalityWorkspaceResponse, SeasonalityWorkspaceRow } from "@/types/seasonality-workspace";
import { GlassCard } from "@/components/ui/GlassCard";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function pct(value: number | null, digits = 1) {
  if (value === null || Number.isNaN(value)) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(digits)}%`;
}

function tone(value: number) {
  return value > 0 ? "var(--accent-up-text)" : value < 0 ? "var(--down-text)" : "var(--text-secondary)";
}

function Metric({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>
      <p className="text-[11px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>{label}</p>
      <p className="mt-2 text-2xl font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{value}</p>
      {detail ? <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{detail}</p> : null}
    </div>
  );
}

function SignalPill({ row, direction }: { row: SeasonalityWorkspaceRow; direction: SeasonalityDirection }) {
  const reliable = direction === "positive" ? row.win_rate >= 60 : row.win_rate <= 40;
  return (
    <span className="inline-flex rounded-full px-2.5 py-1 text-xs font-semibold" style={{ backgroundColor: reliable ? "var(--accent-dim)" : "var(--surface-raised)", color: reliable ? "var(--accent-up-text)" : "var(--text-secondary)" }}>
      {reliable ? "Higher consistency" : "Review context"}
    </span>
  );
}

export function SeasonalityWorkspace() {
  const currentMonth = new Date().getMonth() + 1;
  const [month, setMonth] = useState(currentMonth);
  const [direction, setDirection] = useState<SeasonalityDirection>("positive");
  const [minYears, setMinYears] = useState(5);
  const [minWinRate, setMinWinRate] = useState(50);
  const [minAverageReturn, setMinAverageReturn] = useState(0);
  const [runRequest, setRunRequest] = useState({ month: currentMonth, direction: "positive" as SeasonalityDirection, minYears: 5, minWinRate: 50, minAverageReturn: 0 });
  const [data, setData] = useState<SeasonalityWorkspaceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");

  useEffect(() => {
    let active = true;
    getSeasonalityWorkspace(runRequest)
      .then((result) => {
        if (!active) return;
        setData(result);
        setError(null);
      })
      .catch((cause) => {
        if (!active) return;
        setData(null);
        setError(cause instanceof ApiError ? cause.message : "Seasonality data could not be loaded.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [runRequest]);

  const visibleRows = useMemo(() => {
    const needle = search.trim().toUpperCase();
    return data?.matches.filter((row) => !needle || row.symbol.includes(needle)) ?? [];
  }, [data, search]);

  function run() {
    setLoading(true);
    setError(null);
    setRunRequest({ month, direction, minYears, minWinRate, minAverageReturn });
  }

  const title = direction === "positive" ? "Seasonal strength" : "Seasonal caution";
  const help = direction === "positive"
    ? "Stocks with a historically positive return for the selected calendar month. This is research evidence, not a buy call."
    : "Stocks with a historically weak return for the selected calendar month. Use this as a risk flag before taking a long trade.";

  return (
    <main className="mx-auto max-w-[1800px] space-y-6 px-4 py-6 md:px-6 md:py-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Research workspace</p>
          <h1 className="mt-1 font-[family-name:var(--font-heading)] text-3xl font-bold" style={{ color: "var(--text-primary)" }}>Seasonality</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>
            Historical calendar-month behaviour from JOVADO&apos;s master database. Choose a month, set your evidence filters, then open any stock for its complete profile.
          </p>
        </div>
        <Link href="/research/stock-profile" className="inline-flex min-h-11 items-center rounded-lg border px-4 py-2.5 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>
          Open stock research
        </Link>
      </header>

      <GlassCard>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Month scanner</p>
            <h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>{title}</h2>
            <p className="mt-1 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>{help}</p>
          </div>
          <div className="flex rounded-xl border p-1" role="tablist" aria-label="Seasonality direction" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>
            {(["positive", "negative"] as const).map((option) => (
              <button key={option} type="button" role="tab" aria-selected={direction === option} onClick={() => setDirection(option)} className="min-h-10 rounded-lg px-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: direction === option ? "var(--accent-dim)" : "transparent", color: direction === option ? "var(--accent-up-text)" : "var(--text-secondary)", outlineColor: "var(--accent-up)" }}>
                {option === "positive" ? "Positive history" : "Caution history"}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="block"><span className="mb-1.5 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Calendar month</span><select value={month} onChange={(event) => setMonth(Number(event.target.value))} className="min-h-11 w-full rounded-lg border px-3 text-sm focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{MONTHS.map((label, index) => <option key={label} value={index + 1}>{label}</option>)}</select></label>
          <label className="block"><span className="mb-1.5 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Minimum years</span><input value={minYears} min={1} max={50} onChange={(event) => setMinYears(Math.max(1, Number(event.target.value) || 1))} type="number" className="min-h-11 w-full rounded-lg border px-3 text-sm focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }} /></label>
          <label className="block"><span className="mb-1.5 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Minimum win rate</span><input value={minWinRate} min={0} max={100} onChange={(event) => setMinWinRate(Math.max(0, Math.min(100, Number(event.target.value) || 0)))} type="number" className="min-h-11 w-full rounded-lg border px-3 text-sm focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }} /></label>
          <label className="block"><span className="mb-1.5 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Minimum average move</span><input value={minAverageReturn} min={0} max={100} step="0.5" onChange={(event) => setMinAverageReturn(Math.max(0, Number(event.target.value) || 0))} type="number" className="min-h-11 w-full rounded-lg border px-3 text-sm focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }} /></label>
          <button type="button" onClick={run} disabled={loading} className="min-h-11 self-end rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{loading ? "Scanning…" : "Run seasonality scan"}</button>
        </div>
      </GlassCard>

      <section aria-live="polite">
        {loading ? <LoadingState /> : null}
        {error ? <ErrorState message={error} onRetry={run} /> : null}
        {data && !loading ? <Results data={data} rows={visibleRows} search={search} onSearch={setSearch} direction={data.direction} /> : null}
      </section>
    </main>
  );
}

function LoadingState() {
  return <div className="grid gap-3 md:grid-cols-3">{[1, 2, 3].map((item) => <div key={item} className="h-28 animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} />)}</div>;
}

function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <GlassCard><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="font-semibold" style={{ color: "var(--down-text)" }}>Seasonality data is unavailable</p><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{message}</p></div><button type="button" onClick={onRetry} className="min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Try again</button></div></GlassCard>;
}

function Results({ data, rows, search, onSearch, direction }: { data: SeasonalityWorkspaceResponse; rows: SeasonalityWorkspaceRow[]; search: string; onSearch: (value: string) => void; direction: SeasonalityDirection }) {
  const coverage = data.coverage;
  return <div className="space-y-5"><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Metric label="Master history" value={`${coverage.first_year ?? "—"}–${coverage.last_year ?? "—"}`} detail={`${coverage.observations.toLocaleString()} completed records · through ${coverage.history_through ?? "—"}`} /><Metric label="Covered symbols" value={coverage.symbols.toLocaleString()} detail="Unique symbols with stored history" /><Metric label="Qualified matches" value={data.match_count.toLocaleString()} detail={`${data.month_name} · ${direction === "positive" ? "positive" : "caution"} history`} /><Metric label="Visible results" value={rows.length.toLocaleString()} detail={search ? "After your symbol filter" : "Top 100 ranked results"} /></div><GlassCard><div className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Ranked evidence</p><h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>{data.month_name} — {direction === "positive" ? "historical strength" : "historical caution"}</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Average return, frequency and range are shown together. Open a symbol before making any decision.</p></div><label className="w-full sm:w-64"><span className="sr-only">Find a symbol in the results</span><input value={search} onChange={(event) => onSearch(event.target.value)} placeholder="Filter a symbol, e.g. RELIANCE" className="min-h-11 w-full rounded-lg border px-3 text-sm focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }} /></label></div>{rows.length === 0 ? <p className="mt-6 rounded-xl border p-5 text-sm" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>No symbol matches these filters. Reduce the evidence thresholds or clear the symbol filter.</p> : <div className="mt-5 overflow-x-auto"><table className="min-w-[920px] w-full border-collapse text-left text-sm"><thead><tr className="border-y" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}><th className="px-3 py-3 font-semibold">Symbol</th><th className="px-3 py-3 font-semibold">Average</th><th className="px-3 py-3 font-semibold">Win rate</th><th className="px-3 py-3 font-semibold">Years</th><th className="px-3 py-3 font-semibold">Median</th><th className="px-3 py-3 font-semibold">Historical range</th><th className="px-3 py-3 font-semibold">Consistency</th><th className="px-3 py-3 font-semibold">Research</th></tr></thead><tbody>{rows.map((row) => <tr key={row.symbol} className="border-b" style={{ borderColor: "var(--border)" }}><td className="px-3 py-3 font-bold" style={{ color: "var(--text-primary)" }}>{row.symbol}</td><td className="px-3 py-3 font-semibold tabular-nums" style={{ color: tone(row.avg_return) }}>{pct(row.avg_return)}</td><td className="px-3 py-3 tabular-nums" style={{ color: "var(--text-primary)" }}>{row.win_rate.toFixed(0)}%</td><td className="px-3 py-3 tabular-nums" style={{ color: "var(--text-primary)" }}>{row.years}</td><td className="px-3 py-3 tabular-nums" style={{ color: tone(row.median_return) }}>{pct(row.median_return)}</td><td className="px-3 py-3 whitespace-nowrap tabular-nums" style={{ color: "var(--text-secondary)" }}>{pct(row.worst_return)} to {pct(row.best_return)}</td><td className="px-3 py-3"><SignalPill row={row} direction={direction} /></td><td className="px-3 py-3"><Link href={`/research/stock-profile/${encodeURIComponent(row.symbol)}?tab=Seasonality`} className="inline-flex min-h-10 items-center rounded-lg border px-3 text-xs font-semibold focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>Open profile</Link></td></tr>)}</tbody></table></div>}</GlassCard></div>;
}
