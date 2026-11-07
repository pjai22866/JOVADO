"use client";

import { upstoxLoginUrl } from "@/lib/api";
import type { LiveChartQuote } from "@/types/chart-intelligence";
import styles from "../chart-intelligence.module.css";

function money(value: number | null | undefined) {
  return value == null ? "—" : `₹${value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatTime(value: string | null | undefined) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  }).format(new Date(value));
}

function countdown(seconds: number | null, sessionVerified: boolean) {
  if (seconds == null) return sessionVerified ? "Regular session closed" : "Session time unavailable";
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")} to 15m close`;
}

function statusLabel(status: LiveChartQuote["status"]) {
  if (status === "LIVE") return "LIVE LTP";
  if (status === "CONNECTING") return "CONNECTING";
  if (status === "TOKEN_INVALID" || status === "TOKEN_REQUIRED") return "TOKEN RENEWAL NEEDED";
  return "LIVE QUOTE UNAVAILABLE";
}

export function LiveMarketPulse({
  quote,
  secondsToClose,
  latestConfirmedAt,
  latestConfirmedClose,
  sessionVerified = false,
}: {
  quote: LiveChartQuote;
  secondsToClose: number | null;
  latestConfirmedAt: string | null;
  latestConfirmedClose: number | null;
  sessionVerified?: boolean;
}) {
  const changeTone = (quote.change ?? 0) > 0 ? "positive" : (quote.change ?? 0) < 0 ? "negative" : "neutral";
  const needsToken = quote.status === "TOKEN_INVALID" || quote.status === "TOKEN_REQUIRED";
  return (
    <section className={styles.liveMarketPulse} data-status={quote.status} aria-labelledby="live-market-heading">
      <div className={styles.livePulseIdentity}>
        <span className={styles.livePulseBadge} data-status={quote.status}><i aria-hidden="true" />{statusLabel(quote.status)}</span>
        <div>
          <h2 id="live-market-heading">Live market monitor</h2>
          <p role="status" aria-atomic="true">{quote.message}</p>
        </div>
      </div>
      <dl className={styles.livePulseMetrics}>
        <div><dt>Live price</dt><dd>{money(quote.ltp)}</dd></div>
        <div><dt>Day change</dt><dd data-tone={changeTone}>{quote.change == null ? "—" : `${quote.change >= 0 ? "+" : ""}${money(quote.change)} (${quote.change_pct?.toFixed(2) ?? "—"}%)`}</dd></div>
        <div><dt>Today volume</dt><dd>{quote.volume?.toLocaleString("en-IN") ?? "—"}</dd></div>
        <div><dt>Quote checked</dt><dd>{formatTime(quote.retrieved_at)}</dd></div>
        <div><dt>Last confirmed 15m</dt><dd>{money(latestConfirmedClose)} · {formatTime(latestConfirmedAt)}</dd></div>
        <div><dt>Next analysis</dt><dd>{countdown(secondsToClose, sessionVerified)}</dd></div>
      </dl>
      <div className={styles.livePulseRule}>
        <span><b>Live preview</b> follows LTP.</span>
        <span><b>Trade decision</b> changes only after a candle closes.</span>
        {needsToken && <a href={upstoxLoginUrl()} target="_blank" rel="noreferrer">Renew Upstox token</a>}
      </div>
    </section>
  );
}
