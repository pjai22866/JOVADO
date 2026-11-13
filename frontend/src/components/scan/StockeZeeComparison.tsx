"use client";

import { useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import styles from "./screener-library.module.css";

type Stock = {
  symbol: string;
  status: "MATCH" | "NO_MATCH" | "DATA_REQUIRED";
  reason: string | null;
  close: number | null;
  delivery_pct?: number | null;
  regular_quantity_ratio?: number | null;
  weighted_delivery_20?: number | null;
  high?: number | null;
  reference_level?: number | null;
};

const labels = {
  both: "Both matched",
  local: "JOVADO only",
  reference: "StockeZee only",
  unavailable: "JOVADO not evaluated",
  outside: "Outside JOVADO universe",
};

type Comparison = keyof typeof labels;
type Reference = { as_of_date: string; symbols: string[]; source: "public" | "audit_snapshot" };
const pageSize = 25;
const number = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const display = (value?: number | null) => value == null ? "—" : number.format(value);

export function StockeZeeComparison({ condition, session, universe, stocks }: {
  condition: string;
  session: string;
  universe: string;
  stocks: Stock[];
}) {
  const [reference, setReference] = useState<Reference | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  async function compare() {
    setLoading(true);
    setReference(null);
    setError("");
    setPage(1);
    try {
      const params = new URLSearchParams({ condition, session });
      const result = await apiFetch<Reference>(
        `/api/technical-screener/stockezee-reference?${params}`,
      );
      if (result.as_of_date !== session) throw new Error("The comparison session changed.");
      setReference(result);
    } catch (error) {
      setError(error instanceof Error ? error.message : "StockeZee comparison is unavailable.");
    } finally {
      setLoading(false);
    }
  }

  const local = new Map(stocks.map(row => [row.symbol, row]));
  const source = new Set(reference?.symbols.filter(symbol => !universe || local.has(symbol)));
  const symbols = reference
    ? new Set([...stocks.filter(row => row.status === "MATCH").map(row => row.symbol), ...source])
    : [];
  const counts = { both: 0, local: 0, reference: 0, unavailable: 0, outside: 0 };
  const rows = Array.from(symbols).sort().map(symbol => {
    const row = local.get(symbol);
    const matched = source.has(symbol);
    const outcome: Comparison = row?.status === "MATCH" ? matched ? "both" : "local"
      : row?.status === "NO_MATCH" ? "reference" : row ? "unavailable" : "outside";
    counts[outcome]++;
    return { symbol, row, matched, outcome };
  });
  const filtered = rows.filter(item =>
    (!filter || item.outcome === filter) && item.symbol.includes(search.trim().toUpperCase()));
  const lastPage = Math.max(1, Math.ceil(filtered.length / pageSize));
  const offset = (page - 1) * pageSize;
  const denominator = 2 * counts.both + counts.local + counts.reference;
  const metric = condition === "stockezee_low_delivery" ? "Delivery %"
    : condition === "stockezee_quantity_spike" ? "Delivery Quantity vs 20D"
      : condition === "stockezee_delivery_above_20d" ? "Delivery % / weighted 20D %" : "Daily high / prior high ₹";

  return <section aria-label="Stock-wise StockeZee comparison" className={styles.resultPanel}>
    <div className={styles.toolbar}>
      <h3>Stock-wise comparison</h3>
      <button type="button" disabled={loading} onClick={() => void compare()}>
        {loading ? "Checking StockeZee…" : reference ? "Refresh StockeZee comparison" : "Compare with StockeZee"}
      </button>
    </div>
    {error && <p className={styles.coverage} role="alert">{error}</p>}
    {reference && <>
      <p className={styles.coverage}>
        {session} · {universe || "All stocks"} · {reference.source === "audit_snapshot" ? "StockeZee audit snapshot" : "StockeZee public results"} · {counts.both} both · {counts.local} JOVADO only · {counts.reference} StockeZee only
        {counts.unavailable > 0 && ` · ${counts.unavailable} not evaluated`}
        {counts.outside > 0 && ` · ${counts.outside} outside JOVADO universe`}
        {denominator > 0 && ` · ${(200 * counts.both / denominator).toFixed(1)}% overlap (F1)`}
      </p>
      <div className={styles.toolbar}>
        <label>Search comparison stocks<input value={search} onChange={event => { setSearch(event.target.value); setPage(1); }} /></label>
        <label>Comparison result<select value={filter} onChange={event => { setFilter(event.target.value); setPage(1); }}>
          <option value="">All results</option>
          {Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
      </div>
      <div className={styles.tableWrap}><table>
        <thead><tr><th>Stock</th><th>JOVADO</th><th>StockeZee</th><th>{metric}</th><th>Result</th></tr></thead>
        <tbody>{filtered.slice(offset, offset + pageSize).map(({ symbol, row, matched, outcome }) =>
          <tr key={symbol}>
            <td>{row ? <Link href={`/research/stock-profile/${encodeURIComponent(symbol)}`}>{symbol}</Link> : symbol}</td>
            <td>{row?.status === "MATCH" ? "Matched" : row?.status === "NO_MATCH" ? "No match" : "—"}</td>
            <td>{matched ? "Matched" : "Not listed"}</td>
            <td>{condition === "stockezee_low_delivery" ? display(row?.delivery_pct)
              : condition === "stockezee_quantity_spike" ? display(row?.regular_quantity_ratio)
                : condition === "stockezee_delivery_above_20d" ? `${display(row?.delivery_pct)} / ${display(row?.weighted_delivery_20)}`
                : `${display(row?.high)} / ${display(row?.reference_level)}`}</td>
            <td title={row?.reason ?? undefined}>{labels[outcome]}</td>
          </tr>)}</tbody>
      </table></div>
      <div className={styles.tableTools}>
        <span role="status">{filtered.length ? offset + 1 : 0}–{Math.min(offset + pageSize, filtered.length)} of {filtered.length}</span>
        <button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>Prev</button>
        <button type="button" disabled={page === lastPage} onClick={() => setPage(page + 1)}>Next</button>
      </div>
    </>}
  </section>;
}
