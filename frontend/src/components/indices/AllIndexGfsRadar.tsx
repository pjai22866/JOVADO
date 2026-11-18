"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getAllIndexGfsRadar } from "@/lib/api";
import type { AllIndexGfsCandidate, AllIndexGfsRadarResponse, GfsBandRead } from "@/types/all-index";

type SideFilter = "ALL" | "BULLISH" | "BEARISH";
type ReadinessFilter = "ALL" | "READY" | "WATCHING";

function formatPrice(value: number | null): string {
  return value === null ? "—" : `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function stageLabel(stage: GfsBandRead["stage"]): string {
  return stage.replaceAll("_", " ").toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function statusTone(status: AllIndexGfsCandidate["status"]): BadgeTone {
  if (status.includes("BULLISH")) return "up";
  if (status.includes("BEARISH")) return "down";
  return "neutral";
}

function statusSide(status: AllIndexGfsCandidate["status"]): Exclude<SideFilter, "ALL"> {
  return status.includes("BEARISH") ? "BEARISH" : "BULLISH";
}

function FrameSummary({ label, read }: { label: string; read: GfsBandRead }) {
  return (
    <div className="min-w-0 rounded-xl border px-3 py-2" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}>
      <p className="text-[11px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>{label}</p>
      <p className="mt-1 text-sm font-semibold" style={{ color: read.side === "BEARISH" ? "var(--down-text)" : "var(--text-primary)" }}>{stageLabel(read.stage)}</p>
      <p className="mt-1 text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>RSI {read.rsi ?? "—"} · {read.ma_context.replaceAll("_", " ")}</p>
    </div>
  );
}

function CandidateRow({ candidate }: { candidate: AllIndexGfsCandidate }) {
  const [expanded, setExpanded] = useState(false);
  const daily = candidate.daily;
  const bearish = candidate.status.includes("BEARISH");

  return (
    <article className="rounded-2xl border p-4" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <Link
            href={`/research/stock-profile/${encodeURIComponent(candidate.symbol)}`}
            className="text-base font-semibold underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2"
            style={{ color: "var(--text-primary)", outlineColor: "var(--accent-up)" }}
          >
            {candidate.symbol}
          </Link>
          <div className="mt-2 flex flex-wrap gap-1.5" aria-label={`${candidate.symbol} index memberships`}>
            {candidate.index_memberships.map((membership) => (
              <span key={membership.index_name} className="rounded-full px-2 py-1 text-[11px] font-medium" style={{ backgroundColor: "var(--accent-dim)", color: "var(--text-primary)" }}>
                {membership.index_name.replace(/^Nifty\s+/i, "")}
              </span>
            ))}
          </div>
        </div>
        <Badge tone={statusTone(candidate.status)}>{candidate.status.replaceAll("_", " ")}</Badge>
      </div>

      <p className="mt-3 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>{candidate.reason}</p>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm" style={{ color: "var(--text-secondary)" }}>
        <span>{bearish ? "Confirm below" : "Confirm above"} <strong className="tabular-nums" style={{ color: "var(--text-primary)" }}>{formatPrice(daily.trigger_level)}</strong></span>
        <span>{bearish ? "Invalid above" : "Invalid below"} <strong className="tabular-nums" style={{ color: "var(--text-primary)" }}>{formatPrice(daily.invalidation_level)}</strong></span>
      </div>

      <button
        type="button"
        onClick={() => setExpanded((value) => !value)}
        aria-expanded={expanded}
        className="mt-3 min-h-11 text-sm font-semibold focus-visible:outline focus-visible:outline-2"
        style={{ color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}
      >
        {expanded ? "Hide timeframe evidence" : "Show timeframe evidence"}
      </button>
      {expanded ? (
        <div className="mt-2 grid gap-2 sm:grid-cols-3">
          <FrameSummary label="Monthly context" read={candidate.monthly} />
          <FrameSummary label="Weekly lifecycle" read={candidate.weekly} />
          <FrameSummary label="Daily readiness" read={candidate.daily} />
        </div>
      ) : null}
    </article>
  );
}

export function AllIndexGfsRadar() {
  const [data, setData] = useState<AllIndexGfsRadarResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [side, setSide] = useState<SideFilter>("ALL");
  const [readiness, setReadiness] = useState<ReadinessFilter>("ALL");
  const [indexName, setIndexName] = useState("ALL");
  const [showAll, setShowAll] = useState(false);
  const [retryVersion, setRetryVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setError(null);
    getAllIndexGfsRadar(controller.signal)
      .then(setData)
      .catch((cause) => {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(
          cause instanceof ApiError && cause.status === 404
            ? "The local TradON service is still on the previous update. Reopen TradON once, then select Try again."
            : cause instanceof ApiError
              ? cause.message
              : "Couldn't load the All-Index RSI–GFS Radar.",
        );
      });
    return () => controller.abort();
  }, [retryVersion]);

  const indexOptions = useMemo(() => {
    if (!data) return [];
    return [...new Set(data.candidates.flatMap((candidate) => candidate.index_memberships.map((membership) => membership.index_name)))].sort((a, b) => a.localeCompare(b));
  }, [data]);
  const filtered = useMemo(() => {
    if (!data) return [];
    return data.candidates.filter((candidate) => {
      const matchesSide = side === "ALL" || statusSide(candidate.status) === side;
      const matchesReadiness = readiness === "ALL" || candidate.status.startsWith(readiness);
      const matchesIndex = indexName === "ALL" || candidate.index_memberships.some((membership) => membership.index_name === indexName);
      return matchesSide && matchesReadiness && matchesIndex;
    });
  }, [data, indexName, readiness, side]);
  const visible = showAll ? filtered : filtered.slice(0, 40);
  const loading = data === null && error === null;

  return (
    <section aria-labelledby="all-index-gfs-heading">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Independent setup finder</p>
          <h2 id="all-index-gfs-heading" className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-semibold" style={{ color: "var(--text-primary)" }}>All-Index RSI–GFS Radar</h2>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Every loaded index constituent is checked by its own Monthly → Weekly → Daily RSI-band lifecycle. Sector leadership is not a condition.</p>
        </div>
        {data ? <Badge tone="dim">{filtered.length} current setups</Badge> : null}
      </div>

      <GlassCard className="p-4">
        <div className="flex flex-wrap items-end gap-3" aria-label="All-Index RSI-GFS filters">
          <div>
            <p className="mb-1 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>Side</p>
            <div className="flex flex-wrap gap-2">
              {(["ALL", "BULLISH", "BEARISH"] as const).map((item) => (
                <button key={item} type="button" onClick={() => { setSide(item); setShowAll(false); }} aria-pressed={side === item} className="min-h-11 rounded-full px-3 text-xs font-semibold focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: side === item ? "var(--accent-up)" : "var(--accent-dim)", color: side === item ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{item === "ALL" ? "All sides" : `${item[0]}${item.slice(1).toLowerCase()} side`}</button>
              ))}
            </div>
          </div>
          <div>
            <p className="mb-1 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>Lifecycle</p>
            <div className="flex flex-wrap gap-2">
              {(["ALL", "READY", "WATCHING"] as const).map((item) => (
                <button key={item} type="button" onClick={() => { setReadiness(item); setShowAll(false); }} aria-pressed={readiness === item} className="min-h-11 rounded-full px-3 text-xs font-semibold focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: readiness === item ? "var(--accent-up)" : "var(--accent-dim)", color: readiness === item ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{item === "ALL" ? "All stages" : item === "READY" ? "Ready" : "Watching"}</button>
              ))}
            </div>
          </div>
          <label className="min-w-52 flex-1" style={{ color: "var(--text-secondary)" }}>
            <span className="mb-1 block text-xs font-medium">Index membership</span>
            <select value={indexName} onChange={(event) => { setIndexName(event.target.value); setShowAll(false); }} className="min-h-11 w-full rounded-lg border px-3 text-sm focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }}>
              <option value="ALL">All loaded indices</option>
              {indexOptions.map((option) => <option key={option} value={option}>{option}</option>)}
            </select>
          </label>
        </div>

        <div className="mt-4" aria-live="polite">
          {loading ? (
            <div className="space-y-2" aria-busy="true">
              <p className="text-sm" style={{ color: "var(--text-secondary)" }}>Checking confirmed candles across the complete index universe…</p>
              {[0, 1, 2].map((item) => <div key={item} className="h-24 animate-pulse rounded-xl" style={{ backgroundColor: "var(--surface)" }} />)}
            </div>
          ) : null}
          {error ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3" style={{ borderColor: "var(--down-text)" }}>
              <p className="text-sm" style={{ color: "var(--down-text)" }}>{error}</p>
              <button type="button" onClick={() => setRetryVersion((value) => value + 1)} className="min-h-11 rounded-lg border px-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--down-text)", color: "var(--down-text)", outlineColor: "var(--accent-up)" }}>Try again</button>
            </div>
          ) : null}
          {data ? (
            <>
              <p className="mb-3 text-sm" style={{ color: "var(--text-secondary)" }}>{data.analysed_count} of {data.universe_count} unique stocks analysed across {data.index_count} loaded indices · {data.data_pending_count} need more history{data.unavailable_count > 0 ? ` · ${data.unavailable_count} unavailable` : ""}{data.as_of ? ` · latest completed candle ${data.as_of}` : ""}</p>
              {visible.length === 0 ? <p className="rounded-xl px-3 py-4 text-sm" style={{ backgroundColor: "var(--surface)", color: "var(--text-secondary)" }}>No current RSI–GFS setup matches these filters. This is a valid scan result; no stock has been filled in as a substitute.</p> : <div className="space-y-3">{visible.map((candidate) => <CandidateRow key={candidate.symbol} candidate={candidate} />)}</div>}
              {filtered.length > visible.length ? <button type="button" onClick={() => setShowAll(true)} className="mt-3 min-h-11 rounded-lg border px-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>Show all {filtered.length} setups</button> : null}
            </>
          ) : null}
        </div>
      </GlassCard>
    </section>
  );
}
