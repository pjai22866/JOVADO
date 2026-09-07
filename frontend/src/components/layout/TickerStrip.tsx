"use client";

import { useEffect, useState } from "react";
import { getIndices, type IndexValue } from "@/lib/api";

// Indices worth surfacing in the strip — the full /indices response has
// all 52, a ticker strip showing all of them is noise, not signal.
const FEATURED = ["Nifty 50", "Nifty Bank", "Nifty IT", "Nifty Auto", "Nifty Pharma", "Nifty FMCG"];

export function TickerStrip() {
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
