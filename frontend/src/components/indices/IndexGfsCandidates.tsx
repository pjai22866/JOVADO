"use client";

import { useCallback, useEffect, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getIndexGfsCandidates } from "@/lib/api";
import type { GfsBandRead, IndexGfsCandidate, IndexGfsCandidatesResponse } from "@/types/all-index";

function price(value: number | null) {
  return value === null ? "—" : `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function stageLabel(stage: GfsBandRead["stage"]) {
  return stage.replaceAll("_", " ").toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function statusTone(status: IndexGfsCandidate["status"]) {
  if (status.includes("BULLISH")) return "var(--accent-up-text)";
  if (status.includes("BEARISH")) return "var(--down-text)";
  return "var(--muted-text)";
}

function FrameRead({ label, read }: { label: string; read: GfsBandRead }) {
  return (
    <div className="min-w-0 rounded-xl border px-3 py-2" style={{ borderColor: "var(--border-subtle)", background: "var(--surface-1)" }}>
      <p className="text-[11px] font-bold uppercase tracking-[0.12em]" style={{ color: "var(--muted-text)" }}>{label}</p>
      <p className="mt-1 text-sm font-semibold" style={{ color: read.side === "BEARISH" ? "var(--down-text)" : "var(--text-primary)" }}>{stageLabel(read.stage)}</p>
      <p className="mt-1 text-xs" style={{ color: "var(--muted-text)" }}>
        RSI {read.rsi ?? "—"} · EMA20/50 {read.ma_context.replaceAll("_", " ")}
      </p>
    </div>
  );
}

function CandidateCard({ candidate, onSelect }: { candidate: IndexGfsCandidate; onSelect: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const daily = candidate.daily;
  const bearish = daily.side === "BEARISH";
  return (
    <article className="rounded-2xl border p-4" style={{ borderColor: "var(--border-subtle)", background: "var(--surface-1)" }}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button onClick={onSelect} className="min-h-11 text-left text-base font-bold" style={{ color: "var(--text-primary)" }}>{candidate.symbol}</button>
        <span className="rounded-full px-3 py-1 text-xs font-bold" style={{ color: statusTone(candidate.status), background: "var(--surface-2)" }}>{candidate.status}</span>
      </div>
      <p className="mt-2 text-sm leading-6" style={{ color: "var(--muted-text)" }}>{candidate.reason}</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        <FrameRead label="Monthly structure" read={candidate.monthly} />
        <FrameRead label="Weekly lifecycle" read={candidate.weekly} />
        <FrameRead label="Daily lifecycle" read={daily} />
      </div>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm" style={{ color: "var(--text-secondary)" }}>
        <span>{bearish ? "Trigger below" : "Trigger above"} <strong>{price(daily.trigger_level)}</strong></span>
        <span>{bearish ? "Invalid above" : "Invalid below"} <strong>{price(daily.invalidation_level)}</strong></span>
      </div>
      <button onClick={() => setExpanded((value) => !value)} className="mt-3 min-h-11 text-sm font-semibold" style={{ color: "var(--accent-up-text)" }} aria-expanded={expanded}>
        {expanded ? "Hide sequence detail" : "Show sequence detail"}
      </button>
      {expanded && (
        <div className="mt-2 rounded-xl px-3 py-3 text-sm leading-6" style={{ background: "var(--surface-2)", color: "var(--muted-text)" }}>
          <p>{daily.reason}</p>
          <p className="mt-1">Side: {daily.side} · Pattern: {daily.pattern.replaceAll("_", " ")} · 40 respected: {daily.support_respected ? "Yes" : "Not yet"} · Green response: {daily.green_response ? "Yes" : "Not yet"} · Bullish divergence: {daily.bullish_divergence ? "Present" : "Not confirmed"}</p>
        </div>
      )}
    </article>
  );
}

export function IndexGfsCandidates({ indexName, onSelectSymbol }: { indexName: string; onSelectSymbol: (symbol: string) => void }) {
  const [data, setData] = useState<IndexGfsCandidatesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const loading = data === null && error === null;

  const reload = useCallback(() => {
    setData(null);
    setError(null);
    setRetry((value) => value + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getIndexGfsCandidates(indexName, controller.signal)
      .then((response) => setData(response))
      .catch((cause) => {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(cause instanceof ApiError ? cause.message : "Couldn't load the GFS RSI-band review.");
      })
    return () => controller.abort();
  }, [indexName, retry]);

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Confirmed candle review</p>
          <h3 className="mt-1 text-lg font-bold" style={{ color: "var(--text-primary)" }}>GFS RSI-band candidates</h3>
          <p className="mt-1 text-sm" style={{ color: "var(--muted-text)" }}>Monthly → Weekly → Daily. Context only, not an automatic trade call.</p>
        </div>
        {data?.as_of && <p className="text-xs" style={{ color: "var(--muted-text)" }}>Latest completed candle: {data.as_of}</p>}
      </div>
      <div className="mt-4" aria-live="polite">
        {loading && <p className="text-sm" style={{ color: "var(--muted-text)" }}>Checking confirmed candles for this index…</p>}
        {error && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3" style={{ borderColor: "var(--down-text)", color: "var(--down-text)" }}>
            <span className="text-sm">{error}</span>
            <button onClick={reload} className="min-h-11 rounded-lg border px-3 text-sm font-semibold" style={{ borderColor: "var(--down-text)" }}>Try again</button>
          </div>
        )}
        {!loading && !error && data && (
          <>
            <p className="mb-3 text-sm" style={{ color: "var(--muted-text)" }}>
              {data.analysed_count} of {data.universe_count} constituents analysed · {data.candidates.length} current candidates{data.data_pending_count > 0 ? ` · ${data.data_pending_count} need more Monthly/Weekly history` : ""}{data.unavailable_count > 0 ? ` · ${data.unavailable_count} without price history` : ""}
            </p>
            {data.candidates.length === 0 ? (
              <p className="rounded-xl px-3 py-4 text-sm" style={{ background: "var(--surface-1)", color: "var(--muted-text)" }}>No current Monthly → Weekly → Daily RSI-band candidate in this index. This is a valid result, not a missing-data error.</p>
            ) : (
              <div className="space-y-3">{data.candidates.map((candidate) => <CandidateCard key={candidate.symbol} candidate={candidate} onSelect={() => onSelectSymbol(candidate.symbol)} />)}</div>
            )}
          </>
        )}
      </div>
    </GlassCard>
  );
}
