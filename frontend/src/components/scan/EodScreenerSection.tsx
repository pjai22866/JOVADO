"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { apiFetch, type IndexValue } from "@/lib/api";
import { groupUniverseIndices } from "@/lib/screener-library";
import styles from "./screener-library.module.css";

type Card = { id: string; title: string; group: string; description: string };
type Row = {
  symbol: string; name: string | null; status: "MATCH" | "NO_MATCH" | "DATA_REQUIRED";
  reason: string | null; close: number | null; change_pct: number | null;
  delivery_pct?: number | null; delivery_quantity?: number | null; volume: number | null;
  open?: number | null; high?: number | null; low?: number | null; reference_level?: number | null;
  avg_delivery_5?: number | null; avg_delivery_20?: number | null;
  quantity_ratio?: number | null; volume_ratio?: number | null;
  recent_delivery?: (number | null)[];
};
type Result = {
  rows: Row[]; as_of_date: string | null; expected_date: string | null;
  reference_from?: string | null; reference_to?: string | null;
  coverage: { total: number; evaluated: number; needs_data: number; matches: number };
};
type Settings = { condition: string; index: string };
type Family = "delivery" | "ohlc";
const integer = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const format = (value: number | null | undefined, suffix = "") => value == null ? "—" : decimal.format(value) + suffix;
const isSame = (a: Settings, b: Settings) => a.condition === b.condition && a.index === b.index;
const deliveryColumns = [
  ["close", "Close ₹", (row: Row) => format(row.close)],
  ["change_pct", "Change %", (row: Row) => format(row.change_pct, "%")],
  ["delivery_pct", "Delivery %", (row: Row) => format(row.delivery_pct, "%")],
  ["volume", "Traded volume", (row: Row) => row.volume == null ? "—" : integer.format(row.volume)],
  ["delivery_quantity", "Est. delivery qty", (row: Row) => row.delivery_quantity == null ? "—" : integer.format(row.delivery_quantity)],
  ["volume_ratio", "Volume vs 20D", (row: Row) => format(row.volume_ratio, "×")],
  ["quantity_ratio", "Delivery qty vs 20D", (row: Row) => format(row.quantity_ratio, "×")],
] as const;
const ohlcColumns = [
  ["open", "Open ₹", (row: Row) => format(row.open)],
  ["high", "High ₹", (row: Row) => format(row.high)],
  ["low", "Low ₹", (row: Row) => format(row.low)],
  ["close", "Close ₹", (row: Row) => format(row.close)],
  ["change_pct", "Change %", (row: Row) => format(row.change_pct, "%")],
  ["reference_level", "Reference level ₹", (row: Row) => format(row.reference_level)],
  ["volume", "Traded volume", (row: Row) => row.volume == null ? "—" : integer.format(row.volume)],
] as const;
type Metric = (typeof deliveryColumns | typeof ohlcColumns)[number][0];

export function EodScreenerSection({ family, indices, indicesError, savedOnly }: {
  family: Family; indices: IndexValue[]; indicesError: string | null; savedOnly: boolean;
}) {
  const isDelivery = family === "delivery";
  const familyLabel = isDelivery ? "Delivery" : "OHLC";
  const columns = isDelivery ? deliveryColumns : ohlcColumns;
  const savedKey = `jovado.technical-screener.${family}.saved.v1`;
  const [cards, setCards] = useState<Card[] | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [catalogRefresh, setCatalogRefresh] = useState(0);
  const [selected, setSelected] = useState<Settings | null>(null);
  const [saved, setSaved] = useState<Settings[]>([]);
  const [saveError, setSaveError] = useState("");
  const [data, setData] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [search, setSearch] = useState("");
  const [group, setGroup] = useState("");
  const [symbolSearch, setSymbolSearch] = useState("");
  const [status, setStatus] = useState("MATCH");
  const [sort, setSort] = useState<{ key: Metric; descending: boolean }>({ key: isDelivery ? "delivery_pct" : "change_pct", descending: true });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const groups = Array.from(new Set(cards?.map(card => card.group)));
  const selectedCard = cards?.find(card => card.id === selected?.condition);
  const grouped = useMemo(() => groupUniverseIndices(indices), [indices]);

  useEffect(() => {
    const controller = new AbortController();
    apiFetch<{ families: { id: string; conditions: Card[] }[] }>("/api/technical-screener/catalog", { signal: controller.signal })
      .then(result => {
        const entry = result.families.find(item => item.id === family);
        if (!entry) throw new Error(`${familyLabel} conditions are unavailable. Check that JOVADO is up to date.`);
        if (!controller.signal.aborted) { setCards(entry.conditions); setCatalogError(""); }
      }).catch(err => { if (!controller.signal.aborted) setCatalogError(err.message); });
    return () => controller.abort();
  }, [catalogRefresh, family, familyLabel]);

  useEffect(() => {
    try {
      const value = JSON.parse(localStorage.getItem(savedKey) ?? "[]");
      if (Array.isArray(value)) setSaved(value.filter(item => item && typeof item.condition === "string" && typeof item.index === "string"));
    } catch { /* Invalid saved settings can be ignored. */ }
  }, [savedKey]);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    const query = new URLSearchParams({ condition: selected.condition, index_name: selected.index });
    apiFetch<Result>(`/api/technical-screener/${family}?${query}`, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [selected, refresh, family]);

  const rows = useMemo(() => (data?.rows ?? [])
    .filter(row => (status === "ALL" || status === row.status) &&
      `${row.symbol} ${row.name ?? ""}`.toLowerCase().includes(symbolSearch.trim().toLowerCase()))
    .sort((a, b) => {
      const left = a[sort.key], right = b[sort.key];
      if (left == null && right == null) return a.symbol.localeCompare(b.symbol);
      if (left == null) return 1;
      if (right == null) return -1;
      return (sort.descending ? right - left : left - right) || a.symbol.localeCompare(b.symbol);
    }), [data, sort, status, symbolSearch]);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const offset = (currentPage - 1) * pageSize;

  function open(settings: Settings) {
    setData(null);
    setError("");
    setPage(1);
    setSelected({ ...settings });
  }

  function toggleSaved(settings: Settings) {
    const next = saved.some(item => isSame(item, settings))
      ? saved.filter(item => !isSame(item, settings))
      : [...saved, settings];
    try {
      localStorage.setItem(savedKey, JSON.stringify(next));
      setSaved(next);
      setSaveError("");
    } catch { setSaveError("This browser could not save your screener."); }
  }

  function exportRows() {
    if (!selectedCard || !data) return;
    const quote = (value: string | number | null | undefined) => `"${String(value ?? "").replaceAll('"', '""')}"`;
    const csv = [
      ["Symbol", "Signal date", "Condition", "Universe", ...(!isDelivery ? ["Reference from", "Reference to"] : []), ...columns.map(([, label]) => label), "Status", "Reason"],
      ...rows.map(row => [row.symbol, data.as_of_date, selectedCard.title, selected?.index || "All stocks",
        ...(!isDelivery ? [data.reference_from, data.reference_to] : []), ...columns.map(([key]) => row[key]), row.status, row.reason]),
    ].map(row => row.map(quote).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8;" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${family}-${selectedCard.id}-${data.as_of_date}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  function renderCard(card: Card, settings: Settings) {
    const isSaved = saved.some(item => isSame(item, settings));
    return <article key={JSON.stringify(settings)} className={`${styles.card} ${card.group === "Bearish Screener" || card.id.startsWith("close_below") ? styles.bearishCard : styles.bullishCard}`}>
      <button type="button" className={styles.cardMain} aria-label={card.title} onClick={() => {
        setSymbolSearch(""); setStatus("MATCH"); open(settings);
      }}>
        <h4>{card.title}</h4><p>{card.description}</p>
        <div className={styles.badges}><span>{settings.index || card.group}</span></div>
        <div className={styles.cardFooter}><strong>View matching stocks <span aria-hidden="true">›</span></strong><small>NSE · EOD</small></div>
      </button>
      <button type="button" className={styles.star} aria-pressed={isSaved} aria-label={`${isSaved ? "Unsave" : "Save"} ${card.title}`} onClick={() => toggleSaved(settings)}>{isSaved ? "★" : "☆"}</button>
    </article>;
  }

  return <section aria-label={`${familyLabel} screener`}>
    {saveError && <p role="alert">{saveError}</p>}
    {catalogError && <p role="alert">{catalogError} <button type="button" onClick={() => { setCatalogError(""); setCatalogRefresh(n => n + 1); }}>Retry</button></p>}
    {!cards && !catalogError && <p role="status">Loading {familyLabel} screeners…</p>}
    {cards && !selectedCard && <>
      <div className={styles.heading}>
        <div><p className={styles.eyebrow}>TECHNICAL SCREENERS · NSE · END-OF-DAY</p><h2>{savedOnly ? `Saved ${familyLabel} screeners` : `${familyLabel} Screener`}</h2>
          <p className={styles.secondary}>{isDelivery ? "Compare NSE delivery participation, volume and price across completed sessions." : "Screen completed NSE daily candles for price action and prior range closes."}</p></div>
        <span className={styles.source}>{cards.length} conditions · EOD</span>
      </div>
      {!savedOnly && <div className={styles.toolbar}>
        <label className={styles.grow}>Search screeners<input value={search} onChange={event => setSearch(event.target.value)} placeholder={isDelivery ? "Try ‘delivery quantity’…" : "Try ‘previous week’…"}/></label>
        <label>Screener group<select value={group} onChange={event => setGroup(event.target.value)}><option value="">All groups</option>{groups.map(name => <option key={name}>{name}</option>)}</select></label>
      </div>}
      {groups.filter(name => !group || savedOnly || name === group).map(name => {
        const groupCards = cards.filter(card => card.group === name &&
          (savedOnly ? saved.some(item => item.condition === card.id) : `${card.title} ${card.description}`.toLowerCase().includes(search.trim().toLowerCase())));
        if (!groupCards.length) return null;
        return <section key={name} className={styles.conditionGroup}>
          <div className={styles.groupHeading}><h3>{name}</h3></div>
          <div className={styles.cardGrid}>{groupCards.flatMap(card => savedOnly
            ? saved.filter(item => item.condition === card.id).map(item => renderCard(card, item))
            : [renderCard(card, { condition: card.id, index: "" })])}</div>
        </section>;
      })}
      {savedOnly && !saved.length && <p className={styles.empty}>Use the star on a {familyLabel} card to save it.</p>}
      {!savedOnly && !cards.some(card => (!group || group === card.group) && `${card.title} ${card.description}`.toLowerCase().includes(search.trim().toLowerCase())) &&
        <p className={styles.empty}>No {familyLabel} screeners match your search.</p>}
    </>}
    {selected && selectedCard && <>
      <button type="button" className={styles.back} onClick={() => setSelected(null)}>← {familyLabel} screeners</button>
      <div className={styles.heading}>
        <div><p className={styles.eyebrow}>{familyLabel.toUpperCase()} · NSE · END-OF-DAY</p><h2>{selectedCard.title}</h2><p className={styles.secondary}>{selectedCard.description}</p></div>
        <button type="button" aria-pressed={saved.some(item => isSame(item, selected))} onClick={() => toggleSaved(selected)}>Save screener</button>
      </div>
      <div className={styles.switcher}><div><strong>SWITCH CONDITION</strong><span>{selectedCard.group}</span></div>
        <div className={styles.switchButtons}>{cards?.filter(card => card.group === selectedCard.group).map(card =>
          <button type="button" key={card.id} aria-pressed={card.id === selected.condition} onClick={() => open({ ...selected, condition: card.id })}>{card.title}</button>)}</div>
      </div>
      <div className={styles.resultPanel}>
        <div className={styles.toolbar}>
          <label>Rows per page<select value={pageSize} onChange={event => { setPageSize(Number(event.target.value)); setPage(1); }}>{[10, 25, 50, 100].map(size => <option key={size} value={size}>{size} rows</option>)}</select></label>
          <label className={styles.grow}>Search stocks<input value={symbolSearch} onChange={event => { setSymbolSearch(event.target.value); setPage(1); }} placeholder="Name or symbol…"/></label>
          <label>Universe<select aria-label="Screener universe" value={selected.index} onChange={event => open({ ...selected, index: event.target.value })}>
            <option value="">All stocks</option>{grouped.map(item => <optgroup key={item.category} label={item.category}>{item.indices.map(index => <option key={index.index_name}>{index.index_name}</option>)}</optgroup>)}
          </select></label>
          <button type="button" disabled={!rows.length} onClick={exportRows}>Export CSV</button>
          <button type="button" onClick={() => { setData(null); setError(""); setRefresh(n => n + 1); }}>Refresh</button>
        </div>
        {indicesError && <p role="alert" className={styles.coverage}>{indicesError}</p>}
        <div className={styles.tableTools}>
          <label>Results<select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
            <option value="MATCH">Matches</option><option value="DATA_REQUIRED">Not evaluated</option><option value="ALL">All records</option>
          </select></label>
          <span role="status">{data ? `${rows.length ? offset + 1 : 0}–${Math.min(offset + pageSize, rows.length)} of ${rows.length}` : error ? "Results unavailable" : "Calculating…"}</span>
          <button type="button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>Prev</button>
          <button type="button" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}>Next</button>
        </div>
        {error && <p role="alert" className={styles.empty}>{error}</p>}
        {data && <>
          <div className={styles.tableWrap}><table><thead><tr><th>Symbol</th>{columns.map(([key, label]) =>
            <th key={key} aria-sort={sort.key === key ? sort.descending ? "descending" : "ascending" : "none"}>
              <button type="button" onClick={() => { setSort({ key, descending: sort.key === key ? !sort.descending : true }); setPage(1); }}>{label}</button>
            </th>)}<th>Details</th></tr></thead><tbody>
            {rows.slice(offset, offset + pageSize).map(row => <tr key={row.symbol}>
              <td><Link href={`/research/stock-profile/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></td>
              {columns.map(([key, , render]) => <td className={styles.number} key={key}>{render(row)}</td>)}
              <td><details><summary>{row.status === "MATCH" ? "Matched" : row.status === "NO_MATCH" ? "Not matched" : "Not evaluated"}</summary>
                {row.reason && <p>{row.reason}</p>}
                {isDelivery && <p>Prior delivery averages · 5D {format(row.avg_delivery_5, "%")} · 20D {format(row.avg_delivery_20, "%")}</p>}
                {selected.condition === "rising_3" && <p>Delivery, oldest first · {row.recent_delivery?.map(value => format(value, "%")).join(" → ")}</p>}
              </details></td>
            </tr>)}
          </tbody></table></div>
          {!rows.length && <p className={styles.empty}>No records for this selection.</p>}
          <p className={styles.coverage}>NSE EOD · {data.as_of_date ?? "No stored session"} · {data.coverage.evaluated} of {data.coverage.total} evaluated · {data.coverage.matches} matches · {data.coverage.needs_data} not evaluated</p>
          {data.reference_from && <p className={styles.coverage}>Reference sessions · {data.reference_from} to {data.reference_to}</p>}
          {data.expected_date && data.expected_date !== data.as_of_date && <p className={styles.coverage}>Awaiting stored data for the completed {data.expected_date} session.</p>}
        </>}
      </div>
      <details className={styles.method}><summary>About this calculation</summary>
        <p>{isDelivery
          ? "Delivery percentage and volume come from the stored NSE daily cash file. Estimated delivery quantity uses traded volume × delivery percentage ÷ 100."
          : "OHLC values come from the stored NSE daily cash file. Previous weeks run Monday through Sunday. All scheduled sessions in a reference window are required."}</p>
        <p>Baselines exclude the current session. Missing required observations are reported separately from failed conditions.</p>
      </details>
    </>}
  </section>;
}
