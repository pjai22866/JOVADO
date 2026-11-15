"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { formatDisplayDate } from "@/lib/date-format";
import { getRelativeStrengthScan, type RelativeStrengthScan } from "@/lib/technical-screener";
import styles from "./screener-library.module.css";

const PAGE_SIZE = 20;
const dateLabel = (day: string | null) => day ? formatDisplayDate(day) : "Unavailable";
const count = (value: number) => value.toLocaleString("en-IN");

function Strength({ value }: { value: number | null }) {
  if (value === null) return <>Unavailable</>;
  return <span className={value > 0 ? styles.up : value < 0 ? styles.down : undefined}>
    {value > 0 ? "+" : ""}{value.toFixed(2)}%
  </span>;
}

export function RelativeStrengthSection() {
  const [request, setRequest] = useState(0);
  const [result, setResult] = useState<{ request: number; data?: RelativeStrengthScan; error?: string }>();
  const [view, setView] = useState<"stocks" | "sectors">("stocks");
  const [sector, setSector] = useState("");
  const [status, setStatus] = useState("MATCH");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const controller = new AbortController();
    getRelativeStrengthScan(controller.signal)
      .then(data => { if (!controller.signal.aborted) setResult({ request, data }); })
      .catch(error => {
        if (!controller.signal.aborted) {
          setResult({ request, error: error instanceof Error ? error.message : "Unable to load relative strength." });
        }
      });
    return () => controller.abort();
  }, [request]);

  const current = result?.request === request ? result : undefined;
  const data = current?.data;
  const rows = (data?.rows ?? []).filter(row =>
    (status === "ALL" || row.status === status) &&
    (!sector || Object.hasOwn(row.sector_rs, sector)) &&
    row.symbol.includes(query.trim().toUpperCase())
  );
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const currentPage = Math.min(page, pages);

  function openSector(name: string) {
    setSector(name);
    setQuery("");
    setPage(1);
    setView("stocks");
  }

  return <section aria-label="Relative Strength screener">
    <div className={styles.heading}>
      <div><h2>Relative Strength</h2><p className={styles.secondary}>All NSE stocks · 20 completed sessions · Nifty 50 benchmark</p></div>
      <button type="button" disabled={!current} onClick={() => setRequest(request + 1)}>Refresh</button>
    </div>
    <div className={styles.timeframes} role="group" aria-label="Relative Strength results">
      <button type="button" aria-pressed={view === "stocks"} onClick={() => setView("stocks")}>Stock Leaders</button>
      <button type="button" aria-pressed={view === "sectors"} onClick={() => setView("sectors")}>Sector Leaders</button>
    </div>
    {!current && <p className={styles.empty} role="status">Loading completed NSE results…</p>}
    {current?.error && <p className={styles.empty} role="alert">{current.error}</p>}
    {data && <>
      <div className={styles.coverage} role="status">
        <strong>{data.as_of_date ? `Completed through ${dateLabel(data.as_of_date)}` : "Rankings unavailable"}</strong>
        {" · "}{count(data.coverage.evaluated)} of {count(data.coverage.total)} stocks evaluated
        {" · "}{count(data.coverage.matches)} leaders · {count(data.coverage.needs_data)} not evaluated
        {" · "}{data.coverage.sectors_evaluated} of {data.sectors.length} sectors evaluated
        {data.as_of_date && data.start_date && <p>Comparison window {dateLabel(data.start_date)} to {dateLabel(data.as_of_date)}</p>}
        {!data.as_of_date && <p>
          Expected session {dateLabel(data.expected_date)} · Latest stored NSE stock session {dateLabel(data.latest_stock_date)}
          {" · "}Latest official Nifty 50 session {dateLabel(data.latest_benchmark_date)}. {data.reason ?? "A complete 21-close window is required."}
        </p>}
      </div>
      {view === "stocks" ? <>
        <div className={styles.toolbar}>
          <label className={styles.grow}>Search symbol<input value={query} onChange={event => { setQuery(event.target.value); setPage(1); }} /></label>
          <label>Sector<select value={sector} onChange={event => { setSector(event.target.value); setPage(1); }}>
            <option value="">All sectors</option>
            {data.sectors.map(item => <option key={item.name}>{item.name}</option>)}
          </select></label>
          <label>Results<select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
            <option value="MATCH">Top 10% · Positive RS</option>
            <option value="ALL">All stocks</option>
            <option value="DATA_REQUIRED">Not evaluated</option>
          </select></label>
        </div>
        {rows.length === 0 ? <p className={styles.empty}>No stocks match these filters.</p> : <>
          <div className={styles.tableWrap}><table aria-label="Stock relative strength">
            <thead><tr><th scope="col">Stock</th><th scope="col">NSE rank</th><th scope="col">RS vs Nifty 50</th><th scope="col">RS vs sector</th><th scope="col">Sector benchmark</th><th scope="col">Status</th></tr></thead>
            <tbody>{rows.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE).map(row => {
              const benchmark = sector || Object.keys(row.sector_rs)[0];
              return <tr key={row.symbol}>
                <th scope="row"><Link href={`/research/stock-profile/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></th>
                <td className={styles.number}>{row.rank === null ? "—" : count(row.rank)}</td>
                <td className={styles.number}><Strength value={row.rs_vs_nifty} /></td>
                <td className={styles.number}><Strength value={row.sector_rs[benchmark] ?? null} /></td>
                <td className={styles.number}>{benchmark || "Unmapped"}</td>
                <td>{row.status === "DATA_REQUIRED"
                  ? <details><summary>Not evaluated</summary><p>{row.reason}</p></details>
                  : row.status === "MATCH" ? "Leader" : "Evaluated"}</td>
              </tr>;
            })}</tbody>
          </table></div>
          <div className={styles.toolbar} aria-label="Stock results pagination">
            <button type="button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>Prev</button>
            <span className={styles.secondary}>{count((currentPage - 1) * PAGE_SIZE + 1)}–{count(Math.min(currentPage * PAGE_SIZE, rows.length))} of {count(rows.length)}</span>
            <button type="button" disabled={currentPage === pages} onClick={() => setPage(currentPage + 1)}>Next</button>
          </div>
        </>}
      </> : <div className={styles.tableWrap}><table aria-label="Sector relative strength">
        <thead><tr><th scope="col">Sector</th><th scope="col">RS vs Nifty 50</th><th scope="col">Status</th></tr></thead>
        <tbody>{data.sectors.map(item => <tr key={item.name}>
          <th scope="row"><button type="button" onClick={() => openSector(item.name)}>{item.name} →</button></th>
          <td className={styles.number}><Strength value={item.rs_vs_nifty} /></td>
          <td>{item.reason
            ? <details><summary>Not evaluated</summary><p>{item.reason}</p></details>
            : (item.rs_vs_nifty ?? 0) > 0 ? "Outperforming" : (item.rs_vs_nifty ?? 0) < 0 ? "Underperforming" : "Matching"}</td>
        </tr>)}</tbody>
      </table></div>}
      <details className={styles.method}>
        <summary>How Relative Strength is calculated</summary>
        <p>RS is the percentage change of the stock or sector close divided by the benchmark close over 20 sessions. All 21 closes must be present on the same NSE sessions.</p>
        <p>The top 10% cutoff rounds up. Stocks also need positive RS vs Nifty 50. Sector filters keep the NSE-wide rank. Sector membership uses the current constituent lists. With multiple memberships, the table uses the selected sector or the first by name.</p>
        <p>Sources: NSE daily stock closes and official Nifty Indices closing values. Stock closes use unadjusted prices.</p>
      </details>
    </>}
  </section>;
}
