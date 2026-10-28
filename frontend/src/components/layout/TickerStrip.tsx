"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { apiFetch, getIndices, type IndexValue } from "@/lib/api";
import { usableHomeLive, type HomeLive } from "@/lib/home-live";
import { currentMoodQuote } from "@/lib/home-mood";

// Indices worth surfacing in the strip — the full /indices response has
// all 52, a ticker strip showing all of them is noise, not signal.
const FEATURED = ["Nifty 50", "Nifty Bank", "Nifty IT", "Nifty Auto", "Nifty Pharma", "Nifty FMCG"];

export function TickerStrip() {
  const pathname = usePathname();
  return pathname === "/" ? <CurrentHomeTicker /> : <SavedTicker />;
}

function CurrentHomeTicker() {
  const [snapshot, setSnapshot] = useState<HomeLive | null>(null);
  const [closing, setClosing] = useState<HomeLive|null>(null);
  const closingChecked = useRef(0);
  const [failed, setFailed] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    async function read() {
      if (busy || controller.signal.aborted) return;
      busy = true;
      try {
        const value = await apiFetch<HomeLive>("/api/home/live", {signal: AbortSignal.any([controller.signal, AbortSignal.timeout(20000)])});
        if (!controller.signal.aborted) {
          setSnapshot(value); setFailed(false); setNow(Date.now());
          if (value.is_market_open === false && Date.now()-closingChecked.current>180000) {
            const result=await apiFetch<{closing?:HomeLive}>("/api/home/overview",{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(20000)])});
            if (!controller.signal.aborted) {setClosing(result.closing || null);closingChecked.current=Date.now();}
          }
        }
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      } finally {
        busy = false;
      }
    }
    void read();
    const timer = setInterval(() => {
      setNow(Date.now());
      if (!document.hidden) void read();
    }, 5000);
    const visible = () => {
      setNow(Date.now());
      if (!document.hidden) void read();
    };
    document.addEventListener("visibilitychange", visible);
    return () => {
      controller.abort(); clearInterval(timer);
      document.removeEventListener("visibilitychange", visible);
    };
  }, []);

  const usable = usableHomeLive(snapshot, failed, now);
  const isClosing=snapshot?.is_market_open === false && !!closing?.usable;
  const featured = isClosing ? FEATURED.map(name=>closing?.indices?.find(row=>row.name===name)).filter(row=>!!row && row.change_pct!==null) : usable ? FEATURED.map(name => snapshot?.indices?.find(row => row.name === name))
    .filter(row => currentMoodQuote(row, snapshot!.session_date!, now)) : [];
  const stamp = (value?: string) => value?.length===10 ? `Close ${value}` : value ? new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata", dateStyle: "short", timeStyle: "short",
  }) + " IST" : "Awaiting quote";
  const reason = failed ? "Current quote refresh failed" : snapshot?.is_market_open === false
    ? "NSE session closed · current quotes unavailable" : snapshot?.reason || "Checking current-session quotes…";

  return <div className="h-10 overflow-x-auto border-b focus-visible:outline-2 focus-visible:outline-offset-[-2px]"
    role="region" aria-label="Current Home index snapshots" tabIndex={0}
    style={{borderColor: "var(--border)", backgroundColor: "var(--bg)"}}>
    <div className="flex h-full w-max items-center gap-6 px-6 text-xs">
      {featured.length ? <>
        <span className="whitespace-nowrap" style={{color: "var(--text-secondary)"}}>{isClosing ? "Closing review" : "Current snapshots"} · {stamp(isClosing ? closing?.as_of : snapshot?.as_of)}</span>
        {featured.map(row => {
          if (!row) return null;
          const move = row.change_pct!;
          return <div key={row.name} className="flex items-center gap-2 whitespace-nowrap" title={`Quote as of ${stamp(row.as_of)}; provider previous-close change`}>
            <span style={{color: "var(--text-secondary)"}}>{row.name}</span>
            <strong style={{color: "var(--text-primary)"}}>{row.price?.toLocaleString("en-IN", {maximumFractionDigits: 2})}</strong>
            <span style={{color: move > 0 ? "var(--accent-up-text)" : move < 0 ? "var(--down-text)" : "var(--text-secondary)"}}>
              {move > 0 ? "▲" : move < 0 ? "▼" : "•"} {Math.abs(move).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2})}%
            </span>
          </div>;
        })}
      </> : <span className="whitespace-nowrap" role="status" style={{color: "var(--text-secondary)"}}>{reason}</span>}
    </div>
  </div>;
}

function SavedTicker() {
  const [indices, setIndices] = useState<IndexValue[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    getIndices()
      .then((res) => {
        if (cancelled) return;
        const featured = FEATURED.map((name) => res.indices.find((i) => i.index_name === name)).filter(
          (i): i is IndexValue => Boolean(i?.ok)
        );
        setIndices(featured.length > 0 ? featured : res.indices.filter((i) => i.ok).slice(0, 8));
      })
      .catch(() => setIndices([]));
    return () => {
      cancelled = true;
    };
  }, []);

  if (indices === null) {
    return (
      <div className="h-10 border-b" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }} />
    );
  }

  if (indices.length === 0) return null;

  // Duplicate the list so the marquee loops seamlessly.
  const items = [...indices, ...indices];

  return (
    <div
      className="group h-10 overflow-hidden border-b"
      style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}
    >
      <div className="flex h-full w-max animate-[ticker_35s_linear_infinite] items-center gap-8 px-6 group-hover:[animation-play-state:paused]">
        {items.map((idx, i) => {
          const up = (idx.chg_pct ?? 0) >= 0;
          return (
            <div key={`${idx.index_name}-${i}`} className="flex items-center gap-2 whitespace-nowrap text-sm">
              <span style={{ color: "var(--text-secondary)" }}>{idx.index_name}</span>
              <span className="font-[family-name:var(--font-heading)] font-semibold" style={{ color: "var(--text-primary)" }}>
                {idx.value?.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
              </span>
              <span style={{ color: up ? "var(--accent-up-text)" : "var(--down-text)" }}>
                {up ? "▲" : "▼"} {Math.abs(idx.chg_pct ?? 0).toFixed(2)}%
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
