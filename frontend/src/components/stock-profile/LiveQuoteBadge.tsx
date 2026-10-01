"use client";

import { useEffect, useState } from "react";
import { getLiveChartQuote } from "@/lib/api";
import type { LiveChartQuote } from "@/types/chart-intelligence";
import { usePageVisibility } from "@/hooks/usePageVisibility";

export function LiveQuoteBadge({ symbol }: { symbol: string }) {
  const [quote, setQuote] = useState<LiveChartQuote | null>(null);
  const isPageVisible = usePageVisibility();
  useEffect(() => {
    if (!isPageVisible) return;
    let cancelled = false;
    const poll = () => getLiveChartQuote(symbol).then((value) => { if (!cancelled) setQuote(value); }).catch(() => undefined);
    poll();
    const timer = window.setInterval(poll, 30_000);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [isPageVisible, symbol]);
  if (!quote || quote.status !== "LIVE" || quote.ltp == null) return null;
  const up = (quote.change ?? 0) >= 0;
  return <span className="rounded-full border px-2.5 py-1 text-[10px] font-semibold tabular-nums" title="Live Upstox LTP; analysis still uses confirmed candles" style={{ borderColor: up ? "var(--accent-up)" : "var(--down)", color: up ? "var(--accent-up-text)" : "var(--down-text)" }}>LIVE ₹{quote.ltp.toLocaleString("en-IN", { maximumFractionDigits: 2 })} · {up ? "+" : ""}{(quote.change_pct ?? 0).toFixed(2)}%</span>;
}
