"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import styles from "./screener-library.module.css";

const families = {
  trend: "Trend Indicator",
  oscillators: "Overbought / Sold",
  sma: "SMA",
  ohlc: "OHLC",
  "price-action": "Price Action",
  candlestick: "Candlestick Patterns",
  delivery: "Delivery",
  volume: "Volume Based",
};
type Family = keyof typeof families;
const labels = {
  both: "Both matched",
  local: "TradON only",
  reference: "StockeZee only",
  unavailable: "TradON not evaluated",
  outside: "Outside TradON universe",
  neither: "Absent from both match lists",
};
type Outcome = keyof typeof labels;
type ListedOutcome = Exclude<Outcome, "neither">;
type Scanner = {
  id: string;
  family: Family;
  title: string;
  url: string;
  f1: number | null;
  eligible: number;
  vendorCount: number;
  caveat: "undated" | "cap" | null;
  stocks: Record<ListedOutcome, string[]>;
};
type Missing = { family: Family; title: string; timeframe: string; reason: string };
type Snapshot = { session: string; universe: number; scans: Scanner[]; missing: Missing[] };
type AuditRow = { key: string; title: string; outcome: Outcome; caveat?: Scanner["caveat"]; score?: number | null };

const listedOutcomes: ListedOutcome[] = ["both", "local", "reference", "unavailable", "outside"];
const pageSize = 25;
const score = (value?: number | null) => value == null ? "—" : `${(100 * value).toFixed(1)}%`;
const stockezeeMatched = (outcome: Outcome) => outcome !== "local" && outcome !== "neither";

const findings: Partial<Record<Family, string>> = {
  trend: "The 34 Trend Indicator formulas were also checked on stored Nifty 50 candles. That check measures TradON’s calculation. Compare the vendor’s indicator timestamp, lookback and candle inputs before tuning the rules.",
  oscillators: "The 9 November replay without the Muhurat candle improved the RSI midline cross comparison. Confirm the vendor’s effective session across more dates before changing RSI 14 or Fast RSI 7.",
  sma: "Some published averages differ even when the close agrees. Confirm the exact SMA input sessions, special-session policy and adjustment basis before changing crossover logic.",
  "price-action": "The previous-day high rule improved from 61.9% to 90.3% using today’s high. That version is available as a separate StockeZee Compatibility preset.",
  delivery: "On this session, delivery ≤30% reached 97.6% and a delivery spike ≥1.5× reached 93.7%. Both are available as separate StockeZee Compatibility presets.",
  candlestick: "Check which open and close fields StockeZee uses, then compare candle bodies and wicks on the same OHLC data before adjusting pattern thresholds.",
  volume: "Some StockeZee CMF rows fall outside the vendor-described bands. Confirm which candle and CMF value were used before copying the thresholds.",
  ohlc: "Gap Up reached 90.9% on this session. For the remaining rules, check whether the trigger uses a prior close, an intraday extreme or a confirmed close.",
};

export function StockeZeeAudit() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [mode, setMode] = useState<"scanner" | "stock" | "coverage">("scanner");
  const [family, setFamily] = useState("");
  const [scanner, setScanner] = useState("macd_cross_above_signal_line");
  const [stock, setStock] = useState("");
  const [outcome, setOutcome] = useState("");
  const [timeframe, setTimeframe] = useState("Daily");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const controller = new AbortController();
    void fetch("/screener-audits/stockezee-2026-11-11.json", { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error("Audit snapshot could not load.");
        return response.json() as Promise<Snapshot>;
      })
      .then(setSnapshot)
      .catch(() => { if (!controller.signal.aborted) setLoadError(true); });
    return () => controller.abort();
  }, []);

  function changeMode(next: typeof mode) {
    setMode(next);
    setOutcome("");
    setPage(1);
  }

  if (loadError) return <p className={styles.empty} role="alert">The saved audit could not load. Reload TradON to try again.</p>;
  if (!snapshot) return <p className={styles.empty} role="status">Loading the saved StockeZee audit…</p>;

  const scans = snapshot.scans.filter(item => !family || item.family === family);
  const selected = scans.find(item => item.id === scanner) ?? scans[0];
  const symbol = stock.trim().toUpperCase();
  const scannerRows: AuditRow[] = selected ? listedOutcomes.flatMap(result =>
    selected.stocks[result].map(ticker => ({ key: ticker, title: ticker, outcome: result, caveat: selected.caveat })),
  ).sort((a, b) => a.title.localeCompare(b.title)) : [];
  const stockRows: AuditRow[] = symbol ? scans.map(item => ({
    key: item.id, title: item.title,
    outcome: listedOutcomes.find(result => item.stocks[result].includes(symbol)) ?? "neither",
    caveat: item.caveat, score: item.f1,
  })) : [];
  const filtered = (mode === "scanner" ? scannerRows : stockRows).filter(item =>
    (!outcome || item.outcome === outcome) && (mode === "stock" || item.title.includes(symbol)));
  const missing = snapshot.missing.filter(item => item.timeframe === timeframe && (!family || item.family === family));
  const total = mode === "coverage" ? missing.length : filtered.length;
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  const start = (page - 1) * pageSize;

  return <section aria-label="StockeZee stock-wise audit">
    <div className={styles.heading}>
      <div>
        <p className={styles.eyebrow}>NSE · {snapshot.session} · SAVED AUDIT</p>
        <h2>StockeZee stock-wise audit</h2>
        <p className={styles.secondary}>147 Daily comparisons across eight families. Vendor overlap is separate from calculation accuracy.</p>
      </div>
    </div>
    <div className={styles.timeframes} role="group" aria-label="Audit view">
      <button type="button" aria-pressed={mode === "scanner"} onClick={() => changeMode("scanner")}>By scanner</button>
      <button type="button" aria-pressed={mode === "stock"} onClick={() => changeMode("stock")}>By stock</button>
      <button type="button" aria-pressed={mode === "coverage"} onClick={() => changeMode("coverage")}>Unverified coverage</button>
    </div>
    <div className={styles.toolbar}>
      <label>Family<select value={family} onChange={event => { setFamily(event.target.value); setPage(1); }}>
        <option value="">All families</option>
        {Object.entries(families).map(([id, title]) => <option key={id} value={id}>{title}</option>)}
      </select></label>
      {mode === "scanner" && <label>Screener<select value={selected?.id ?? ""} onChange={event => { setScanner(event.target.value); setPage(1); }}>
        {scans.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select></label>}
      {mode === "coverage"
        ? <label>Timeframe<select value={timeframe} onChange={event => { setTimeframe(event.target.value); setPage(1); }}>
            <option>Daily</option><option>1H</option><option>1m</option>
          </select></label>
        : <>
          <label>Stock symbol<input value={stock} placeholder="e.g. 360ONE" onChange={event => { setStock(event.target.value); setPage(1); }} /></label>
          <label>Result<select value={outcome} onChange={event => { setOutcome(event.target.value); setPage(1); }}>
            <option value="">All results</option>
            {(mode === "stock" ? [...listedOutcomes, "neither" as const] : listedOutcomes).map(key =>
              <option key={key} value={key}>{labels[key]}</option>)}
          </select></label>
        </>}
    </div>
    {mode === "scanner" && selected && <>
      <p className={styles.secondary}>
        {selected.stocks.both.length} both · {selected.stocks.local.length} TradON only · {selected.stocks.reference.length} StockeZee only
        {" · "}{score(selected.f1)} F1{selected.caveat ? " (provisional)" : ""}
        {" · "}{selected.eligible} of {snapshot.universe} TradON stocks evaluated · {selected.vendorCount} vendor matches returned
      </p>
      {selected.caveat === "undated" && <p className={styles.secondary}>StockeZee returned zero rows with no session date. Treat this comparison as provisional.</p>}
      {selected.caveat === "cap" && <p className={styles.secondary}>StockeZee returned 2,000 rows. Its public result may be capped.</p>}
      <p className={styles.secondary}>{findings[selected.family]}{" "}<a href={selected.url} target="_blank" rel="noreferrer">StockeZee source</a></p>
    </>}
    {mode === "stock" && !symbol && <p className={styles.empty}>Enter an exact NSE symbol to check it across the saved scanners.</p>}
    {mode === "coverage" && <p className={styles.secondary}>79 Daily, 90 hourly and one ORB condition had insufficient comparable reference results for this audit.</p>}
    {(mode !== "stock" || symbol) && <div className={styles.resultPanel}>
      <div className={styles.tableWrap}><table>
        {mode === "coverage"
          ? <>
            <thead><tr><th scope="col">Screener</th><th scope="col">Family</th><th scope="col">Why it was unscored</th></tr></thead>
            <tbody>{missing.slice(start, start + pageSize).map(item => <tr key={`${item.family}:${item.title}`}>
              <td>{item.title}</td><td>{families[item.family]}</td><td>{item.reason}</td>
            </tr>)}</tbody>
          </>
          : <>
            <thead><tr><th scope="col">{mode === "scanner" ? "Stock" : "Screener"}</th><th scope="col">TradON</th><th scope="col">StockeZee</th><th scope="col">Result</th>{mode === "stock" && <th scope="col">Scanner F1</th>}</tr></thead>
            <tbody>{filtered.slice(start, start + pageSize).map(item => <tr key={item.key}>
              <td>{mode === "scanner" && item.outcome !== "outside" ? <Link href={`/research/stock-profile/${encodeURIComponent(item.title)}`}>{item.title}</Link> : item.title}</td>
              <td>{item.outcome === "both" || item.outcome === "local" ? "Matched" : item.outcome === "reference" ? "No match" : "—"}</td>
              <td>{stockezeeMatched(item.outcome) ? "Matched" : "Not listed"}</td>
              <td>{labels[item.outcome]}</td>
              {mode === "stock" && <td>{score(item.score)}{item.caveat ? " · provisional" : ""}</td>}
            </tr>)}</tbody>
          </>}
      </table></div>
      {!total && <p className={styles.empty}>No rows for these filters.</p>}
      <div className={styles.tableTools}>
        <span role="status">{total ? start + 1 : 0}–{Math.min(start + pageSize, total)} of {total}</span>
        <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>Prev</button>
        <button type="button" disabled={page >= lastPage} onClick={() => setPage(page + 1)}>Next</button>
      </div>
    </div>}
    <details className={styles.method}>
      <summary>How to read this audit</summary>
      <p>F1 counts agreement on matched stocks. Vendor matches outside the TradON universe or with insufficient TradON data are excluded from that score. A missing ticker in both saved lists does not establish whether TradON could evaluate it.</p>
      <p>The scan uses a single saved session. Validate candidate changes on later sessions and compare the underlying values before relying on any overlap threshold.</p>
    </details>
  </section>;
}
