"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getManualWatchlist, getSectorStockActionDesk, saveManualWatchlistItem } from "@/lib/api";
import type { SectorStockActionDeskResponse, SectorStockActionRow } from "@/types/all-index";

type WindowDays = 5 | 10 | 15 | 20;
type SideFilter = "ALL" | SectorStockActionRow["side"];

function signed(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function toneForSide(side: SectorStockActionRow["side"]): BadgeTone {
  return side === "BULLISH" ? "up" : "down";
}

function evidence(row: SectorStockActionRow): string {
  const pieces = [
    `OBV ${row.obv_trend.toLowerCase()}`,
    `delivery ${row.delivery_state}`,
    row.rsi === null ? "RSI —" : `RSI ${row.rsi.toFixed(0)}`,
  ];
  if (row.divergence !== "NONE") pieces.push(`${row.divergence.toLowerCase()} divergence`);
  return pieces.join(" · ");
}

function readableLoadError(cause: unknown): string {
  if (cause instanceof ApiError && cause.status === 404) {
    return "TradON’s local service is still on the previous update. Reopen TradON once, then select Try again.";
  }
  return cause instanceof ApiError ? cause.message : "Couldn't build the sector-to-stock review list.";
}

export function SectorStockActionDesk() {
  const [days, setDays] = useState<WindowDays>(20);
  const [side, setSide] = useState<SideFilter>("ALL");
  const [data, setData] = useState<{ days: WindowDays; value: SectorStockActionDeskResponse } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retryVersion, setRetryVersion] = useState(0);
  const [savedSymbols, setSavedSymbols] = useState<Set<string>>(new Set());
  const [savingSymbol, setSavingSymbol] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setError(null);
    getSectorStockActionDesk(days)
      .then((value) => { if (active) setData({ days, value }); })
      .catch((cause) => { if (active) setError(readableLoadError(cause)); });
    return () => { active = false; };
  }, [days, retryVersion]);

  useEffect(() => {
    let active = true;
    getManualWatchlist()
      .then((result) => { if (active) setSavedSymbols(new Set(result.items.map((item) => item.symbol))); })
      // The desk remains usable even if the optional personal watchlist is
      // temporarily unavailable. Its evidence is independent of that list.
      .catch(() => undefined);
    return () => { active = false; };
  }, []);

  const isLoading = data?.days !== days && !error;
  const rows = useMemo(
    () => (data?.days === days ? data.value.rows : []).filter((row) => side === "ALL" || row.side === side),
    [data, days, side],
  );

  const addToWatchlist = async (row: SectorStockActionRow) => {
    if (savedSymbols.has(row.symbol)) return;
    setSavingSymbol(row.symbol);
    try {
      await saveManualWatchlistItem(
        row.symbol,
        `Added from ${days}D ${row.side.toLowerCase()} sector review: ${row.sector}.`,
        [],
      );
      setSavedSymbols((current) => new Set([...current, row.symbol]));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Stock could not be added to My Watchlist.");
    } finally {
      setSavingSymbol(null);
    }
  };

  return (
    <section aria-labelledby="sector-stock-action-heading">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Step 3 · stock review</p>
          <h2 id="sector-stock-action-heading" className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-semibold" style={{ color: "var(--text-primary)" }}>Sector → Stock Action Desk</h2>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Stocks appear because their sector is leading or lagging and their relative evidence is visible. This is a review queue, not an automatic trade signal.</p>
        </div>
        {data?.days === days ? <Badge tone="dim">{rows.length} stocks to review</Badge> : null}
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2" aria-label="Action desk period">
        <span className="mr-1 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>Completed closes:</span>
        {([5, 10, 15, 20] as const).map((window) => (
          <button key={window} type="button" onClick={() => setDays(window)} className="min-h-10 rounded-full px-3 text-xs font-semibold focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: days === window ? "var(--accent-up)" : "var(--accent-dim)", color: days === window ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{window}D</button>
        ))}
        <span className="mx-1 h-5 w-px" style={{ backgroundColor: "var(--border-default)" }} />
        {(["ALL", "BULLISH", "BEARISH"] as const).map((filter) => (
          <button key={filter} type="button" onClick={() => setSide(filter)} className="min-h-10 rounded-full px-3 text-xs font-semibold focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: side === filter ? "var(--accent-dim)" : "transparent", color: side === filter ? "var(--text-primary)" : "var(--text-secondary)", outlineColor: "var(--accent-up)" }}>{filter === "ALL" ? "All sides" : filter === "BULLISH" ? "Bullish side" : "Bearish side"}</button>
        ))}
      </div>

      {error ? (
        <GlassCard>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm" style={{ color: "var(--down-text)" }}>{error}</p>
            <button
              type="button"
              onClick={() => setRetryVersion((version) => version + 1)}
              className="min-h-10 rounded-lg border px-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2"
              style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}
            >
              Try again
            </button>
          </div>
        </GlassCard>
      ) : isLoading ? (
        <div className="space-y-2" aria-busy="true" aria-live="polite">
          <p className="text-sm" style={{ color: "var(--text-secondary)" }}>Checking selected sectors and their confirmed stock evidence…</p>
          {[0, 1, 2, 3].map((key) => <div key={key} className="h-16 animate-pulse rounded-xl" style={{ backgroundColor: "var(--surface)" }} />)}
        </div>
      ) : rows.length === 0 ? (
        <GlassCard><p className="text-sm" style={{ color: "var(--text-secondary)" }}>No stock has confirmed evidence for this side and window yet. Nothing has been filled with a substitute.</p></GlassCard>
      ) : (
        <GlassCard className="overflow-hidden p-0">
          <div className="hidden grid-cols-[minmax(120px,1.1fr)_minmax(130px,1fr)_minmax(155px,1.25fr)_minmax(145px,1.2fr)_minmax(170px,1.35fr)] gap-3 border-b px-4 py-3 text-[11px] font-semibold uppercase tracking-wide lg:grid" style={{ borderColor: "var(--border-default)", color: "var(--text-secondary)" }}>
            <span>Stock / side</span><span>Sector</span><span>Relative evidence</span><span>Flow / RSI</span><span>Next review</span>
          </div>
          <div className="divide-y" style={{ borderColor: "var(--border-default)" }}>
            {rows.map((row) => (
              <article key={`${row.side}-${row.sector}-${row.symbol}`} className="grid gap-3 px-4 py-4 lg:grid-cols-[minmax(120px,1.1fr)_minmax(130px,1fr)_minmax(155px,1.25fr)_minmax(145px,1.2fr)_minmax(170px,1.35fr)] lg:items-center">
                <div>
                  <Link href={`/research/stock-profile/${encodeURIComponent(row.symbol)}`} className="font-semibold underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2" style={{ color: "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{row.symbol}</Link>
                  <div className="mt-1"><Badge tone={toneForSide(row.side)}>{row.side === "BULLISH" ? "Bullish-sector review" : "Bearish-sector review"}</Badge></div>
                </div>
                <div>
                  <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{row.sector.replace(/^Nifty\s+/i, "")}</p>
                  <p className="mt-1 text-xs tabular-nums" style={{ color: row.sector_outperformance_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>sector vs Nifty {signed(row.sector_outperformance_pct)}</p>
                </div>
                <div className="text-sm tabular-nums" style={{ color: "var(--text-secondary)" }}>
                  <p>vs Nifty <span className="font-semibold" style={{ color: row.vs_nifty_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{signed(row.vs_nifty_pct)}</span></p>
                  <p className="mt-1">vs sector <span className="font-semibold" style={{ color: row.vs_sector_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{signed(row.vs_sector_pct)}</span></p>
                  <p className="mt-1 text-xs">streak: Nifty {row.nifty_outperform_streak_days}d · sector {row.sector_outperform_streak_days}d</p>
                </div>
                <p className="text-sm leading-5" style={{ color: "var(--text-secondary)" }}>{evidence(row)}</p>
                <div>
                  <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{row.next_review}</p>
                  <p className="mt-1 text-xs leading-5" style={{ color: row.gfs_status ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{row.gfs_status ? `${row.gfs_status.replace(/_/g, " ")} · ${row.gfs_reason}` : "GFS context has no eligible setup at this time."}</p>
                  <button
                    type="button"
                    disabled={savedSymbols.has(row.symbol) || savingSymbol === row.symbol}
                    onClick={() => void addToWatchlist(row)}
                    className="mt-2 min-h-10 rounded-lg border px-3 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline focus-visible:outline-2"
                    style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}
                  >
                    {savedSymbols.has(row.symbol) ? "In My Watchlist" : savingSymbol === row.symbol ? "Saving…" : "Add to My Watchlist"}
                  </button>
                </div>
              </article>
            ))}
          </div>
        </GlassCard>
      )}
      {data?.days === days && data.value.unavailable_sectors.length > 0 ? <p className="mt-3 text-xs" style={{ color: "var(--down-text)" }}>Unavailable sector stock history: {data.value.unavailable_sectors.join(", ")}. Those sectors are excluded; none are estimated.</p> : null}
    </section>
  );
}
