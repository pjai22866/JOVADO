"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  getSymbolResearchReport,
  getWatchlistDesk,
  importTradingTracker,
  saveDeskWatchlistItem,
  savePositionRecord,
  saveRiskPlan,
  type RiskPlanInput,
  type TrackerRow,
  type WatchlistDeskData,
} from "@/lib/api";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import { buildCanonicalChartSeries } from "@/lib/research-v2-adapter";
import type { SymbolResearchResponse } from "@/types/research-v2";

const PriceChart = dynamic(
  () => import("@/components/stock-profile/PriceChart").then((mod) => mod.PriceChart),
  { ssr: false, loading: () => <div className="m-3 h-[520px] animate-pulse rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} /> },
);

type DeskTab = "watchlist" | "tracker" | "risk" | "positions";
type Direction = "LONG" | "SHORT";

const DEFAULT_PLAN: RiskPlanInput = { symbol: "", direction: "LONG", capital_available: 0, max_loss: 0, entry_price: 0, stop_loss: 0, target_price: null, notes: null };
const MONTHS: Record<string, string> = { Jan: "01", Feb: "02", Mar: "03", Apr: "04", May: "05", Jun: "06", Jul: "07", Aug: "08", Sep: "09", Oct: "10", Nov: "11", Dec: "12" };

function money(value: number | null | undefined) {
  return value === null || value === undefined ? "—" : new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(value);
}

function asNumber(value: string | number | null | undefined) {
  if (typeof value === "number") return value;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function fmtDate(value: string | null | undefined) {
  if (!value) return "—";
  const iso = value.slice(0, 10).match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (iso) return `${iso[3]}-${iso[2]}-${iso[1]}`;
  const short = value.match(/^(\d{2})-([A-Za-z]{3})-(\d{2,4})$/);
  if (short && MONTHS[short[2]]) return `${short[1]}-${MONTHS[short[2]]}-${short[3].length === 2 ? `20${short[3]}` : short[3]}`;
  return value;
}

function toIsoDate(value: string) {
  const parts = value.trim().split("-");
  if (parts.length !== 3 || parts[0].length !== 2 || parts[1].length !== 2 || parts[2].length !== 4) return null;
  return `${parts[2]}-${parts[1]}-${parts[0]}`;
}

function numberInput(value: number | null | undefined) { return value === null || value === undefined || value === 0 ? "" : String(value); }

function Field({ label, value, onChange, hint, type = "number" }: { label: string; value: number | string; onChange: (value: string) => void; hint?: string; type?: "number" | "text" }) {
  return <label className="block"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>{label}</span><input value={value} type={type} min={type === "number" ? 0 : undefined} step={type === "number" ? "any" : undefined} onChange={(event) => onChange(event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm outline-none focus-visible:ring-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }} />{hint ? <span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>{hint}</span> : null}</label>;
}

function Metric({ label, value, tone = "default" }: { label: string; value: string; tone?: "default" | "up" | "down" }) {
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : "var(--text-primary)";
  return <div className="rounded-lg border px-3 py-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs" style={{ color: "var(--text-secondary)" }}>{label}</p><p className="mt-1 text-lg font-bold tabular-nums" style={{ color }}>{value}</p></div>;
}

function SelectedResearchChart({ symbol }: { symbol: string }) {
  const [report, setReport] = useState<SymbolResearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    setReport(null); setError(null);
    void getSymbolResearchReport(symbol, { includeCharts: true, signal: controller.signal })
      .then((response) => { if (!controller.signal.aborted) setReport(response); })
      .catch((reason) => { if (!controller.signal.aborted) setError(reason instanceof ApiError ? reason.message : "Research chart is unavailable for this stock."); });
    return () => controller.abort();
  }, [symbol]);
  if (error) return <div className="m-3 rounded-xl border p-4 text-sm" role="alert" style={{ borderColor: "var(--down-text)", color: "var(--down-text)" }}>{error}</div>;
  if (!report) return <div className="m-3 h-[520px] animate-pulse rounded-xl border" aria-label="Loading selected stock chart" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} />;
  const hasIntraday = report.charts.some((frame) => (frame.timeframe === "1H" || frame.timeframe === "15m") && frame.available);
  return <PriceChart symbol={symbol} hasIntraday={hasIntraday} initialSeries={buildCanonicalChartSeries(report)} />;
}

function CompactRows({ rows, selected, onSelect }: { rows: WatchlistDeskData["items"]; selected: string | null; onSelect: (symbol: string) => void }) {
  if (!rows.length) return <p className="p-6 text-center text-sm" style={{ color: "var(--text-secondary)" }}>No saved stocks in this list.</p>;
  return <div>{rows.map((item) => <button key={item.symbol} type="button" onClick={() => onSelect(item.symbol)} aria-pressed={selected === item.symbol} className="w-full border-b px-4 py-3 text-left transition-opacity hover:opacity-80 focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border)", backgroundColor: selected === item.symbol ? "var(--accent-dim)" : "transparent", outlineColor: "var(--accent-up)" }}><div className="flex items-center justify-between gap-3"><span className="font-mono text-sm font-bold">{item.symbol}</span><span className="text-sm font-semibold tabular-nums">{money(item.last_close)}</span></div><div className="mt-1 flex items-center justify-between gap-2 text-xs" style={{ color: "var(--text-secondary)" }}><span className="truncate">{item.flags.map((flag) => flag.label).join(", ") || item.lists[0]?.name || "Manual"}</span><span>{fmtDate(item.last_close_as_of)}</span></div></button>)}</div>;
}

function TrackerTable({ title, rows, columns, onOpenChart }: { title: string; rows: TrackerRow[]; columns: { key: string; label: string; money?: boolean; date?: boolean }[]; onOpenChart?: (symbol: string) => void }) {
  return <section className="rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><header className="border-b px-4 py-3" style={{ borderColor: "var(--border)" }}><h2 className="font-semibold">{title}</h2><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{rows.length} imported records</p></header><div className="overflow-x-auto"><table className="w-full min-w-[620px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr>{columns.map((column) => <th key={column.key} className="px-3 py-3 font-semibold">{column.label}</th>)}{onOpenChart ? <th className="px-3 py-3">Chart</th> : null}</tr></thead><tbody>{rows.map((row, index) => <tr key={`${row.Symbol ?? "row"}-${index}`} className="border-t" style={{ borderColor: "var(--border)" }}>{columns.map((column) => { const value = row[column.key]; return <td key={column.key} className="max-w-64 px-3 py-3 align-top tabular-nums">{column.money ? money(asNumber(value)) : column.date ? fmtDate(typeof value === "string" ? value : null) : value === null || value === undefined || value === "" ? "—" : String(value)}</td>; })}{onOpenChart ? <td className="px-3 py-3"><button type="button" onClick={() => typeof row.Symbol === "string" && onOpenChart(row.Symbol)} disabled={typeof row.Symbol !== "string"} className="min-h-11 rounded-lg border px-3 text-xs font-semibold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Open chart</button></td> : null}</tr>)}</tbody></table></div></section>;
}

export function WatchlistDesk() {
  const [tab, setTab] = useState<DeskTab>("watchlist");
  const [data, setData] = useState<WatchlistDeskData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedList, setSelectedList] = useState("all");
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [symbol, setSymbol] = useState("");
  const [notes, setNotes] = useState("");
  const [destination, setDestination] = useState("my-watchlist");
  const [selectedFlags, setSelectedFlags] = useState<string[]>([]);
  const [plan, setPlan] = useState<RiskPlanInput>(DEFAULT_PLAN);
  const [positionDate, setPositionDate] = useState("");
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  async function load() {
    try {
      setError(null);
      const next = await getWatchlistDesk();
      setData(next);
      setSelectedSymbol((current) => current ?? next.items[0]?.symbol ?? null);
    } catch (cause) { setError(cause instanceof ApiError ? cause.message : "Watchlist Desk could not load."); }
  }
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    const settings = data?.tracker_import?.snapshot.risk_settings;
    if (!settings || plan.capital_available > 0 || plan.max_loss > 0) return;
    const capital = asNumber(settings.capital) ?? 0;
    const maxLoss = asNumber(settings.max_loss_per_trade) ?? 0;
    if (capital || maxLoss) setPlan((current) => ({ ...current, capital_available: capital, max_loss: maxLoss }));
  }, [data, plan.capital_available, plan.max_loss]);

  const visible = useMemo(() => (data?.items ?? []).filter((item) => selectedList === "all" || item.lists.some((list) => list.list_id === selectedList)), [data, selectedList]);
  const selectedItem = data?.items.find((item) => item.symbol === selectedSymbol) ?? null;
  const riskPerShare = Math.abs(plan.entry_price - plan.stop_loss);
  const calculatedQty = riskPerShare > 0 && plan.entry_price > 0 ? Math.floor(Math.min(plan.capital_available / plan.entry_price, plan.max_loss / riskPerShare)) : 0;
  const rewardRisk = plan.target_price && riskPerShare > 0 ? Math.abs(plan.target_price - plan.entry_price) / riskPerShare : null;
  const validDirection = plan.direction === "LONG" ? plan.stop_loss < plan.entry_price : plan.stop_loss > plan.entry_price;

  function selectStock(next: string) { setSymbol(next); setSelectedSymbol(next); }
  function planSelectedStock() {
    if (!selectedSymbol) return;
    const item = data?.items.find((entry) => entry.symbol === selectedSymbol);
    setPlan((current) => ({ ...current, symbol: selectedSymbol, entry_price: current.symbol === selectedSymbol && current.entry_price > 0 ? current.entry_price : item?.last_close ?? 0 }));
    setTab("risk");
  }
  function updatePlan(key: keyof RiskPlanInput, value: string) {
    setPlan((current) => ({ ...current, [key]: ["symbol", "direction", "notes"].includes(key) ? value : value === "" ? (key === "target_price" ? null : 0) : Number(value) }));
  }
  function toggleFlag(key: string) { setSelectedFlags((current) => current.includes(key) ? current.filter((item) => item !== key) : [...current, key]); }
  async function saveWatchlist(event: React.FormEvent) {
    event.preventDefault();
    if (!symbol) { setNotice("Choose a stock from search suggestions first."); return; }
    try { setSaving(true); await saveDeskWatchlistItem({ symbol, notes: notes.trim() || null, flags: selectedFlags, list_id: destination }); setNotice(`${symbol} saved in the selected list.`); setNotes(""); setSelectedFlags([]); await load(); } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not save this stock."); } finally { setSaving(false); }
  }
  async function savePlan(event: React.FormEvent) {
    event.preventDefault();
    try { setSaving(true); const result = await saveRiskPlan({ ...plan, target_price: plan.target_price || null, notes: plan.notes || null }); setNotice(`${result.symbol}: quantity ${result.quantity}, maximum loss ${money(result.maximum_loss)}.`); await load(); } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not save the risk plan."); } finally { setSaving(false); }
  }
  async function savePosition(event: React.FormEvent) {
    event.preventDefault();
    const openedOn = toIsoDate(positionDate);
    if (!openedOn) { setNotice("Opened-on date must use DD-MM-YYYY."); return; }
    try { setSaving(true); await savePositionRecord({ symbol: plan.symbol, direction: plan.direction, opened_on: openedOn, entry_price: plan.entry_price, quantity: calculatedQty, stop_loss: plan.stop_loss, target_price: plan.target_price || null, notes: plan.notes || null }); setNotice(`${plan.symbol} added as an open manual position.`); await load(); } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not record this position."); } finally { setSaving(false); }
  }
  async function uploadTracker(file: File | undefined) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".xlsx")) { setNotice("Choose an .xlsx tracker file."); return; }
    try { setUploading(true); const result = await importTradingTracker(file); setNotice(`${result.source_filename} imported: ${result.counts.watchlist} watchlist, ${result.counts.positions} positions and ${result.counts.trade_journal} journal records.`); await load(); } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not import this tracker."); } finally { setUploading(false); if (fileInput.current) fileInput.current.value = ""; }
  }
  async function copyList() {
    const title = selectedList === "all" ? "All saved stocks" : data?.lists.find((list) => list.list_id === selectedList)?.name ?? "Watchlist";
    const text = [title, ...visible.map((item) => `${item.symbol}\t${money(item.last_close)}\t${fmtDate(item.last_close_as_of)}\t${item.notes ?? ""}`)].join("\n");
    try { await navigator.clipboard.writeText(text); setNotice(`${title} copied. You choose where to share it.`); } catch { setNotice("Could not copy this list. Use Download CSV instead."); }
  }
  function downloadList() {
    const rows = [["Symbol", "Last close", "As of", "Notes"], ...visible.map((item) => [item.symbol, item.last_close ?? "", fmtDate(item.last_close_as_of), item.notes ?? ""])];
    const csv = rows.map((row) => row.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const anchor = document.createElement("a"); anchor.href = url; anchor.download = "jovado-watchlist.csv"; anchor.click(); URL.revokeObjectURL(url);
    setNotice("CSV is ready to share.");
  }
  function openImportedChart(value: string) { selectStock(value); setTab("watchlist"); }
  const tabButton = (key: DeskTab, label: string) => <button type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)} className="min-h-11 rounded-full px-4 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: tab === key ? "var(--accent-up)" : "var(--accent-dim)", color: tab === key ? "var(--button-primary-text)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{label}</button>;

  return <main className="mx-auto max-w-[1900px] space-y-5 px-4 py-6 md:px-6 md:py-8">
    <header className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Personal trading workspace</p><h1 className="mt-1 font-[family-name:var(--font-heading)] text-3xl font-bold">Watchlist &amp; Trading Desk</h1><p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Choose a stock, review its saved research chart, then plan and track your manual position in one workspace. JOVADO never places a broker order.</p></div><Link href="/research/stock-profile" className="inline-flex min-h-11 items-center rounded-lg border px-4 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>Open research</Link></header>
    <div className="flex flex-wrap gap-2" role="tablist" aria-label="Watchlist Desk section">{tabButton("watchlist", "Trading Desk")}{tabButton("tracker", "Tracker")}{tabButton("risk", "Risk Planner")}{tabButton("positions", "Open Positions")}</div>
    {notice ? <p role="status" className="rounded-lg border px-4 py-3 text-sm" style={{ borderColor: "var(--accent-up)", backgroundColor: "var(--accent-dim)", color: "var(--text-primary)" }}>{notice}</p> : null}
    {error ? <section className="rounded-xl border p-5" role="alert" style={{ borderColor: "var(--down-text)" }}><p style={{ color: "var(--down-text)" }}>{error}</p><button type="button" onClick={() => void load()} className="mt-3 min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--down-text)", color: "var(--down-text)" }}>Try again</button></section> : null}
    {!data && !error ? <div className="h-72 animate-pulse rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} /> : null}

    {data && tab === "watchlist" ? (
      <section className="rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <div className="grid min-h-[700px] 2xl:grid-cols-[280px_minmax(0,1fr)_320px]">
          <section className="order-1 min-w-0 border-b 2xl:order-2 2xl:border-x 2xl:border-b-0" style={{ borderColor: "var(--border)" }}>
            <div className="flex flex-wrap items-start justify-between gap-3 border-b px-4 py-3" style={{ borderColor: "var(--border)" }}>
              <div><h2 className="font-mono text-xl font-bold">{selectedSymbol ?? "Choose a stock"}</h2><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Research chart with your saved levels, notes and arrows.</p></div>
              {selectedItem ? <div className="text-right"><p className="font-semibold tabular-nums">{money(selectedItem.last_close)}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Confirmed close · {fmtDate(selectedItem.last_close_as_of)}</p></div> : null}
            </div>
            {selectedSymbol ? <SelectedResearchChart symbol={selectedSymbol} /> : <div className="grid min-h-[520px] place-items-center p-8 text-center text-sm" style={{ color: "var(--text-secondary)" }}>Choose a stock from the list to open its chart.</div>}
            <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3" style={{ borderColor: "var(--border)" }}>
              <p className="text-xs" style={{ color: "var(--text-secondary)" }}>Only this selected chart loads, so the desk stays light on your Mac.</p>
              <div className="flex flex-wrap gap-2"><button type="button" onClick={planSelectedStock} className="min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Plan position</button><Link href={selectedSymbol ? `/research/stock-profile/${encodeURIComponent(selectedSymbol)}` : "/research/stock-profile"} className="inline-flex min-h-11 items-center rounded-lg px-4 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Full research</Link></div>
            </div>
          </section>
          <aside className="order-2 min-w-0 border-b 2xl:order-1 2xl:border-b-0" style={{ borderColor: "var(--border)" }}>
            <div className="border-b p-4" style={{ borderColor: "var(--border)" }}>
              <label className="block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>
                <span>Active list</span>
                <select value={selectedList} onChange={(event) => setSelectedList(event.target.value)} className="mt-1 min-h-11 w-full rounded-lg border px-3 text-sm font-semibold" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}>
                  <option value="all">All saved stocks</option>
                  {data.lists.map((list) => <option key={list.list_id} value={list.list_id}>{list.name}</option>)}
                </select>
              </label>
              <div className="mt-3 grid grid-cols-2 gap-2"><button type="button" onClick={() => void copyList()} className="min-h-11 rounded-lg border px-3 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Share list</button><button type="button" onClick={downloadList} className="min-h-11 rounded-lg border px-3 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Download CSV</button></div>
              <details className="mt-3 border-t pt-3" style={{ borderColor: "var(--border)" }}>
                <summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold">Add stock</summary>
                <form onSubmit={saveWatchlist} className="space-y-3 pt-2">
                  <SymbolSearch showLabel onSelect={selectStock} />
                  {symbol ? <p className="text-xs font-semibold" style={{ color: "var(--accent-up-text)" }}>Selected: {symbol}</p> : null}
                  <label className="block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}><span>Destination</span><select value={destination} onChange={(event) => setDestination(event.target.value)} className="mt-1 min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}>{data.lists.map((list) => <option key={list.list_id} value={list.list_id}>{list.name}</option>)}</select></label>
                  <label className="block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}><span>Note</span><textarea value={notes} onChange={(event) => setNotes(event.target.value)} className="mt-1 min-h-20 w-full rounded-lg border px-3 py-2 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
                  <div className="flex flex-wrap gap-2">{data.available_flags.map((flag) => <button key={flag.key} type="button" aria-pressed={selectedFlags.includes(flag.key)} onClick={() => toggleFlag(flag.key)} className="min-h-9 rounded-full border px-3 text-xs font-semibold" style={{ borderColor: selectedFlags.includes(flag.key) ? flag.color : "var(--border)", color: selectedFlags.includes(flag.key) ? flag.color : "var(--text-secondary)" }}>{flag.label}</button>)}</div>
                  <button disabled={saving} className="min-h-11 w-full rounded-lg text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{saving ? "Saving…" : "Save stock"}</button>
                </form>
              </details>
            </div>
            <div className="max-h-[720px] overflow-y-auto"><CompactRows rows={visible} selected={selectedSymbol} onSelect={selectStock} /></div>
          </aside>
          <aside className="order-3 min-w-0" aria-label="Position workspace">
            <div className="border-b p-4" style={{ borderColor: "var(--border)" }}><div className="flex items-start justify-between gap-3"><div><h2 className="font-semibold">Position workspace</h2><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>Plan manually before recording a position.</p></div><span className="rounded-full border px-2 py-1 text-[11px] font-semibold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Plan only</span></div></div>
            <div className="space-y-4 p-4"><p className="rounded-lg border px-3 py-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><span className="block font-mono font-bold">{selectedSymbol ?? "Choose a stock"}</span><span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>{selectedItem ? `${money(selectedItem.last_close)} · confirmed ${fmtDate(selectedItem.last_close_as_of)}` : "Select a watchlist row to begin."}</span></p><dl className="grid grid-cols-2 gap-2 text-sm"><div className="rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><dt className="text-xs" style={{ color: "var(--text-secondary)" }}>Entry plan</dt><dd className="mt-1 font-semibold tabular-nums">{money(plan.symbol === selectedSymbol && plan.entry_price > 0 ? plan.entry_price : selectedItem?.last_close)}</dd></div><div className="rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><dt className="text-xs" style={{ color: "var(--text-secondary)" }}>Risk / share</dt><dd className="mt-1 font-semibold tabular-nums">{plan.symbol === selectedSymbol ? money(riskPerShare || null) : "Set plan"}</dd></div><div className="rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><dt className="text-xs" style={{ color: "var(--text-secondary)" }}>Suggested quantity</dt><dd className="mt-1 font-semibold tabular-nums">{plan.symbol === selectedSymbol && calculatedQty > 0 ? calculatedQty : "Set plan"}</dd></div><div className="rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><dt className="text-xs" style={{ color: "var(--text-secondary)" }}>Reward : risk</dt><dd className="mt-1 font-semibold tabular-nums">{plan.symbol === selectedSymbol && rewardRisk ? `${rewardRisk.toFixed(2)}R` : "Add target"}</dd></div></dl><p className="rounded-lg border-l-2 px-3 py-3 text-xs leading-5" style={{ borderColor: "var(--accent-up)", backgroundColor: "var(--accent-dim)", color: "var(--text-secondary)" }}>Quantity is based on the capital and maximum loss you enter. You always make the final decision.</p><div className="grid gap-2 sm:grid-cols-2 2xl:grid-cols-1"><button type="button" onClick={planSelectedStock} disabled={!selectedSymbol} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Open Risk Planner</button><button type="button" onClick={() => setTab("positions")} className="min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Review open positions</button></div></div>
          </aside>
        </div>
        <section className="border-t px-4 py-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-sm font-semibold">Open position snapshot</h2><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{data.positions.length ? `${data.positions.length} manually recorded open position${data.positions.length === 1 ? "" : "s"}.` : "No open positions recorded yet."}</p></div><button type="button" onClick={() => setTab("positions")} className="min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Open positions</button></div></section>
      </section>
    ) : null}

    {data && tab === "tracker" ? <section className="space-y-5"><section className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><div className="flex flex-wrap items-start justify-between gap-4"><div><h2 className="text-xl font-bold">Excel Trading Tracker</h2><p className="mt-1 max-w-2xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Import a private .xlsx snapshot. It stays separate from your original spreadsheet and gives the same records a chart-first JOVADO view.</p></div><div><input ref={fileInput} id="tracker-file" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" className="sr-only" onChange={(event) => void uploadTracker(event.target.files?.[0])} /><label htmlFor="tracker-file" className="inline-flex min-h-11 cursor-pointer items-center rounded-lg px-4 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)", opacity: uploading ? 0.55 : 1 }}>{uploading ? "Importing…" : "Import Excel tracker"}</label></div></div>{data.tracker_import ? <p className="mt-4 text-xs" style={{ color: "var(--text-secondary)" }}>Current snapshot: {data.tracker_import.source_filename} · imported {fmtDate(data.tracker_import.imported_at)}</p> : <p className="mt-4 rounded-lg border px-3 py-3 text-sm" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>No tracker imported yet. Choose your .xlsx file above.</p>}</section>{data.tracker_import ? <TrackerView data={data.tracker_import.snapshot} onOpenChart={openImportedChart} /> : null}</section> : null}

    {data && tab === "risk" ? <section className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]"><form onSubmit={savePlan} className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Manual calculation only</p><h2 className="mt-1 text-xl font-bold">Risk Planner</h2><p className="mt-2 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Quantity is capped by your available capital and your own maximum loss. No order is placed.</p><div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3"><div><SymbolSearch showLabel onSelect={(picked) => { selectStock(picked); updatePlan("symbol", picked); }} />{plan.symbol ? <p className="mt-2 text-xs font-semibold" style={{ color: "var(--accent-up-text)" }}>Selected: {plan.symbol}</p> : null}</div><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Direction</span><select value={plan.direction} onChange={(event) => setPlan((current) => ({ ...current, direction: event.target.value as Direction }))} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}><option value="LONG">Long</option><option value="SHORT">Short</option></select></label><Field label="Available capital (₹)" value={numberInput(plan.capital_available)} onChange={(value) => updatePlan("capital_available", value)} /><Field label="Maximum loss (₹)" value={numberInput(plan.max_loss)} onChange={(value) => updatePlan("max_loss", value)} hint="Your own stop-loss limit for this plan." /><Field label="Entry price (₹)" value={numberInput(plan.entry_price)} onChange={(value) => updatePlan("entry_price", value)} /><Field label="Stop loss (₹)" value={numberInput(plan.stop_loss)} onChange={(value) => updatePlan("stop_loss", value)} /><Field label="Target price (₹, optional)" value={numberInput(plan.target_price)} onChange={(value) => updatePlan("target_price", value)} /><label className="block sm:col-span-2 lg:col-span-3"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Plan note</span><input value={plan.notes ?? ""} onChange={(event) => updatePlan("notes", event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} placeholder="Your setup or invalidation context" /></label></div><button disabled={saving || !plan.symbol || calculatedQty < 1 || !validDirection} className="mt-5 min-h-11 rounded-lg px-5 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{saving ? "Saving…" : "Save risk plan"}</button>{!validDirection && plan.entry_price > 0 && plan.stop_loss > 0 ? <p className="mt-2 text-sm" role="alert" style={{ color: "var(--down-text)" }}>For {plan.direction.toLowerCase()}, the stop must be on the risk side of entry.</p> : null}</form><aside className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><h2 className="text-lg font-bold">Plan summary</h2><dl className="mt-4 space-y-3 text-sm"><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Risk per share</dt><dd className="font-semibold tabular-nums">{money(riskPerShare || null)}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Maximum quantity</dt><dd className="font-semibold tabular-nums">{calculatedQty || "—"}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Capital needed</dt><dd className="font-semibold tabular-nums">{money(calculatedQty * plan.entry_price || null)}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Maximum loss</dt><dd className="font-semibold tabular-nums">{money(calculatedQty * riskPerShare || null)}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Reward : risk</dt><dd className="font-semibold tabular-nums">{rewardRisk ? `${rewardRisk.toFixed(2)}R` : "Add target"}</dd></div></dl></aside></section> : null}

    {data && tab === "positions" ? <section className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]"><div className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="text-lg font-bold">Open positions</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Manual records only. Latest local daily close is shown when available.</p><div className="mt-4 overflow-x-auto"><table className="w-full min-w-[700px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr className="border-b" style={{ borderColor: "var(--border)" }}><th className="px-3 py-3">Stock</th><th className="px-3 py-3">Opened</th><th className="px-3 py-3">Entry / Stop</th><th className="px-3 py-3">Quantity</th><th className="px-3 py-3">Last close</th><th className="px-3 py-3">Open P&amp;L*</th></tr></thead><tbody>{data.positions.map((position) => { const pnl = position.last_close === null ? null : (position.direction === "LONG" ? position.last_close - position.entry_price : position.entry_price - position.last_close) * position.quantity; return <tr key={position.position_id} className="border-b" style={{ borderColor: "var(--border)" }}><td className="px-3 py-3 font-mono font-bold">{position.symbol}<span className="mt-1 block font-sans text-xs font-normal" style={{ color: "var(--text-secondary)" }}>{position.direction}</span></td><td className="px-3 py-3">{fmtDate(position.opened_on)}</td><td className="px-3 py-3 tabular-nums">{money(position.entry_price)}<span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>Stop {money(position.stop_loss)}</span></td><td className="px-3 py-3 tabular-nums">{position.quantity}</td><td className="px-3 py-3 tabular-nums">{money(position.last_close)}<span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>{fmtDate(position.last_close_as_of)}</span></td><td className="px-3 py-3 font-semibold tabular-nums" style={{ color: pnl === null ? "var(--text-secondary)" : pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{pnl === null ? "Unavailable" : money(pnl)}</td></tr>; })}{data.positions.length === 0 ? <tr><td colSpan={6} className="px-3 py-12 text-center" style={{ color: "var(--text-secondary)" }}>No open positions recorded.</td></tr> : null}</tbody></table></div><p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>*Indicative daily-close view, not live broker P&amp;L.</p></div><form onSubmit={savePosition} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="text-lg font-bold">Record a position</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Uses values currently entered in Risk Planner.</p><div className="mt-4 space-y-3"><p className="rounded-lg border px-3 py-2 text-sm" style={{ borderColor: "var(--border)" }}>{plan.symbol || "Select a stock in Risk Planner first"} · {plan.direction} · Qty {calculatedQty || "—"}</p><Field label="Opened on" type="text" value={positionDate} onChange={setPositionDate} hint="DD-MM-YYYY, for example 08-10-2026." /></div><button disabled={saving || !plan.symbol || !toIsoDate(positionDate) || calculatedQty < 1} className="mt-5 min-h-11 w-full rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{saving ? "Saving…" : "Record open position"}</button></form></section> : null}
  </main>;
}

function TrackerView({ data, onOpenChart }: { data: NonNullable<WatchlistDeskData["tracker_import"]>["snapshot"]; onOpenChart: (symbol: string) => void }) {
  const performance = data.performance;
  const risk = data.risk_settings;
  const charges = data.charges;
  return <div className="space-y-5"><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6"><Metric label="Completed trades" value={String(performance.total_trades ?? "—")} /><Metric label="Win rate" value={performance.win_rate === null ? "—" : `${performance.win_rate ?? "—"}%`} /><Metric label="Net P&L" value={money(asNumber(performance.net_pnl))} tone={(asNumber(performance.net_pnl) ?? 0) >= 0 ? "up" : "down"} /><Metric label="Profit factor" value={performance.profit_factor === null ? "—" : String(performance.profit_factor ?? "—")} /><Metric label="Capital" value={money(asNumber(risk.capital))} /><Metric label="Max loss / trade" value={money(asNumber(risk.max_loss_per_trade))} /></div><div className="rounded-xl border p-4 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="font-semibold">Imported tracker rules</p><p className="mt-2" style={{ color: "var(--text-secondary)" }}>Risk per trade: {risk.max_risk_per_trade_pct ?? "—"}% · Daily loss cap: {money(asNumber(risk.max_daily_loss))} · Max positions: {risk.max_open_positions ?? "—"} · Sector cap: {risk.max_sector_concentration_pct ?? "—"}%</p>{data.warnings.map((warning) => <p key={warning} className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>{warning}</p>)}</div><section className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="font-semibold">Charges calculator</h2><div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Metric label="Segment" value={String(charges.segment ?? "—")} /><Metric label="Total charges" value={money(asNumber(charges.total_charges))} /><Metric label="Net P&L after charges" value={money(asNumber(charges.net_pnl))} tone={(asNumber(charges.net_pnl) ?? 0) >= 0 ? "up" : "down"} /><Metric label="Break-even price" value={money(asNumber(charges.break_even_price))} /></div></section><TrackerTable title="Tracker Watchlist" rows={data.watchlist} columns={[{ key: "Symbol", label: "Stock" }, { key: "Company Name", label: "Company" }, { key: "Sector", label: "Sector" }, { key: "CMP (₹)", label: "CMP", money: true }, { key: "Target (₹)", label: "Target", money: true }, { key: "Stop Loss (₹)", label: "Stop", money: true }, { key: "Setup", label: "Setup" }]} onOpenChart={onOpenChart} /><TrackerTable title="Position Tracker" rows={data.positions} columns={[{ key: "Symbol", label: "Stock" }, { key: "Segment", label: "Segment" }, { key: "Trade Type", label: "Type" }, { key: "Entry Date", label: "Entry date", date: true }, { key: "Remaining Qty", label: "Remaining" }, { key: "Avg Cost (₹)", label: "Average", money: true }, { key: "Target (₹)", label: "Target", money: true }, { key: "Stop Loss (₹)", label: "Stop", money: true }, { key: "Status", label: "Status" }]} onOpenChart={onOpenChart} /><TrackerTable title="Partial Exits" rows={data.partial_exits} columns={[{ key: "Exit Date", label: "Exit date", date: true }, { key: "Symbol", label: "Stock" }, { key: "Exit Qty", label: "Qty" }, { key: "Exit Price (₹)", label: "Exit", money: true }, { key: "Net P&L (₹)", label: "Net P&L", money: true }, { key: "Reason / Notes", label: "Notes" }]} onOpenChart={onOpenChart} /><TrackerTable title="Trade Journal" rows={data.trade_journal} columns={[{ key: "Date", label: "Date", date: true }, { key: "Symbol", label: "Stock" }, { key: "Segment", label: "Segment" }, { key: "Direction", label: "Direction" }, { key: "Net P&L (₹)", label: "Net P&L", money: true }, { key: "Setup / Strategy", label: "Setup" }, { key: "Notes & Lessons", label: "Notes" }]} onOpenChart={onOpenChart} /></div>;
}
