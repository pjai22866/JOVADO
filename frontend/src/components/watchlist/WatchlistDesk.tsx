"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  createDeskWatchlist,
  getSymbolResearchReport,
  getWatchlistDesk,
  getPortfolioOverview,
  getPortfolios,
  getLiveChartQuote,
  getPortfolioPerformance,
  getPortfolioJournal,
  getPortfolioTradeGate,
  getGcdCycleReport,
  importTradingTracker,
  createPortfolio,
  saveDeskWatchlistItem,
  savePortfolioPosition,
  recordPortfolioPartialExit,
  addPortfolioPositionShares,
  saveRiskPlan,
  savePortfolioJournal,
  savePortfolioTradeGate,
  unlockPortfolio,
  type PortfolioOverview,
  type PortfolioProfile,
  type PortfolioPerformance,
  type DailyJournalEntry,
  type TradeGateData,
  type RiskPlanInput,
  type TrackerRow,
  type WatchlistDeskData,
} from "@/lib/api";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import { PortfolioTelegramSharing } from "./PortfolioTelegramSharing";
import { buildCanonicalChartSeries } from "@/lib/research-v2-adapter";
import type { SymbolResearchResponse } from "@/types/research-v2";

const PriceChart = dynamic(
  () => import("@/components/stock-profile/PriceChart").then((mod) => mod.PriceChart),
  { ssr: false, loading: () => <div className="m-3 h-[520px] animate-pulse rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} /> },
);

type DeskTab = "watchlist" | "positions" | "journal" | "tracker" | "risk";
type Direction = "LONG" | "SHORT";

const DEFAULT_PLAN: RiskPlanInput = { symbol: "", direction: "LONG", sizing_mode: "MAX_LOSS", sizing_value: 0, entry_price: 0, stop_loss: 0, target_price: null, instrument_type: "EQUITY", expiry_date: null, strike_price: null, option_side: null, lot_size: 1, setup: null, thesis: null, notes: null };
const MONTHS: Record<string, string> = { Jan: "01", Feb: "02", Mar: "03", Apr: "04", May: "05", Jun: "06", Jul: "07", Aug: "08", Sep: "09", Oct: "10", Nov: "11", Dec: "12" };
function todayDdMmYyyy() { const now = new Date(); return `${String(now.getDate()).padStart(2, "0")}-${String(now.getMonth() + 1).padStart(2, "0")}-${now.getFullYear()}`; }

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

function Field({ label, value, onChange, hint, type = "number" }: { label: string; value: number | string; onChange: (value: string) => void; hint?: string; type?: "number" | "text" | "password" }) {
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

function PortfolioOverviewPanel({ profiles, activeProfile, overview, busy, onCreate, onUnlock, onLock }: { profiles: PortfolioProfile[]; activeProfile: PortfolioProfile | null; overview: PortfolioOverview | null; busy: boolean; onCreate: (name: string, password: string, capital: number) => void; onUnlock: (portfolioId: string, password: string) => void; onLock: () => void }) {
  const [name, setName] = useState("");
  const [capital, setCapital] = useState("");
  const [password, setPassword] = useState("");
  const [selected, setSelected] = useState("");
  const [unlockPassword, setUnlockPassword] = useState("");
  const [mode, setMode] = useState<"unlock" | "create">(profiles.length ? "unlock" : "create");
  const targetId = selected || profiles[0]?.portfolio_id || "";
  if (!activeProfile) return <section className="mx-auto max-w-xl rounded-xl border p-6" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Private capital record</p><h2 className="mt-1 text-2xl font-bold">Portfolio Overview</h2><p className="mt-2 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Each Portfolio is separate and opens only with its own password. Plans do not appear here until you explicitly record an open position.</p><div className="mt-5 flex gap-2"><button type="button" onClick={() => setMode("unlock")} disabled={!profiles.length} className="min-h-10 rounded-lg px-4 text-sm font-semibold disabled:opacity-40" style={{ backgroundColor: mode === "unlock" ? "var(--accent-dim)" : "transparent" }}>Unlock Portfolio</button><button type="button" onClick={() => setMode("create")} className="min-h-10 rounded-lg px-4 text-sm font-semibold" style={{ backgroundColor: mode === "create" ? "var(--accent-dim)" : "transparent" }}>Create Portfolio</button></div>{mode === "create" ? <form onSubmit={(event) => { event.preventDefault(); onCreate(name, password, Number(capital)); }} className="mt-5 space-y-3"><Field label="Portfolio name" type="text" value={name} onChange={setName} hint="For example: Jaimin — Core Capital" /><Field label="Starting capital (₹)" value={capital} onChange={setCapital} /><Field label="Portfolio password" type="password" value={password} onChange={setPassword} hint="At least 8 characters. It is not stored as plain text." /><button disabled={busy || !name.trim() || password.length < 8 || Number(capital) <= 0} className="min-h-11 w-full rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy ? "Creating…" : "Create and unlock"}</button></form> : <form onSubmit={(event) => { event.preventDefault(); if (targetId) onUnlock(targetId, unlockPassword); }} className="mt-5 space-y-3"><label className="block"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Portfolio</span><select value={targetId} onChange={(event) => setSelected(event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}>{profiles.map((profile) => <option key={profile.portfolio_id} value={profile.portfolio_id}>{profile.name}</option>)}</select></label><Field label="Password" type="password" value={unlockPassword} onChange={setUnlockPassword} /><button disabled={busy || !targetId || !unlockPassword} className="min-h-11 w-full rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy ? "Unlocking…" : "Unlock Portfolio"}</button></form>}</section>;
  const summary = overview?.summary;
  return <section className="space-y-5"><header className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Private capital record</p><h2 className="mt-1 text-2xl font-bold">{activeProfile.name}</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Only positions you explicitly record in this Portfolio appear here.</p></div><button type="button" onClick={onLock} className="min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Lock Portfolio</button></header><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5"><Metric label="Total capital" value={money(summary?.capital)} /><Metric label="Deployed" value={money(summary?.deployed)} /><Metric label="Free cash" value={money(summary?.free_cash)} tone="up" /><Metric label="Open risk at stops" value={money(summary?.open_risk)} tone="down" /><Metric label="Open P&L" value={money(summary?.open_pnl)} tone={(summary?.open_pnl ?? 0) >= 0 ? "up" : "down"} /></div><section className="rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><header className="border-b px-4 py-3" style={{ borderColor: "var(--border)" }}><h3 className="font-semibold">Open positions</h3><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{summary?.position_count ?? 0} recorded position{summary?.position_count === 1 ? "" : "s"} · P&L uses the latest local close, not broker data.</p></header><div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr><th className="px-3 py-3">Stock</th><th className="px-3 py-3">Opened</th><th className="px-3 py-3">Entry / Stop</th><th className="px-3 py-3">Qty</th><th className="px-3 py-3">Deployed</th><th className="px-3 py-3">At-risk</th><th className="px-3 py-3">Open P&amp;L</th></tr></thead><tbody>{(overview?.positions ?? []).map((position) => <tr key={position.position_id} className="border-t" style={{ borderColor: "var(--border)" }}><td className="px-3 py-3 font-mono font-bold">{position.symbol}<span className="mt-1 block font-sans text-xs font-normal" style={{ color: "var(--text-secondary)" }}>{position.direction}</span></td><td className="px-3 py-3">{fmtDate(position.opened_on)}</td><td className="px-3 py-3 tabular-nums">{money(position.entry_price)}<span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>Stop {money(position.stop_loss)}</span></td><td className="px-3 py-3">{position.quantity}</td><td className="px-3 py-3 tabular-nums">{money(position.capital_deployed)}</td><td className="px-3 py-3 tabular-nums" style={{ color: "var(--down-text)" }}>{money(position.maximum_loss)}</td><td className="px-3 py-3 font-semibold tabular-nums" style={{ color: (position.unrealised_pnl ?? 0) >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(position.unrealised_pnl)}</td></tr>)}{!overview?.positions.length ? <tr><td colSpan={7} className="px-3 py-10 text-center" style={{ color: "var(--text-secondary)" }}>No actual positions in this Portfolio yet. Use Trade Plans, then choose “Save as open position”.</td></tr> : null}</tbody></table></div></section></section>;
}

type DisplayPrice = { price: number; asOf: string | null; live: boolean };

function portfolioPnl(position: PortfolioOverview["positions"][number], price: number | null | undefined) {
  if (price === null || price === undefined) return null;
  return (position.direction === "LONG" ? price - position.entry_price : position.entry_price - price) * position.quantity;
}

function PortfolioOpenPositions({ profiles, activeProfile, overview, busy, prices, pricesRefreshing, onCreate, onUnlock, onLock, onRefreshPrices, onPartialExit, onAddShares }: {
  profiles: PortfolioProfile[]; activeProfile: PortfolioProfile | null; overview: PortfolioOverview | null; busy: boolean;
  prices: Record<string, DisplayPrice>; pricesRefreshing: boolean;
  onCreate: (name: string, password: string, capital: number) => void; onUnlock: (portfolioId: string, password: string) => void; onLock: () => void;
  onRefreshPrices: () => void;
  onPartialExit: (positionId: string, payload: { exited_on: string; quantity: number; exit_price: number; charges: number; exit_reason: string | null; notes: string | null }) => Promise<void>;
  onAddShares: (positionId: string, payload: { added_on: string; quantity: number; entry_price: number; charges: number; notes: string | null }) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [capital, setCapital] = useState("");
  const [password, setPassword] = useState("");
  const [selectedProfile, setSelectedProfile] = useState("");
  const [unlockPassword, setUnlockPassword] = useState("");
  const [mode, setMode] = useState<"unlock" | "create">(profiles.length ? "unlock" : "create");
  const [selectedPositionId, setSelectedPositionId] = useState("");
  const [exitDate, setExitDate] = useState(todayDdMmYyyy());
  const [exitQuantity, setExitQuantity] = useState("");
  const [exitPrice, setExitPrice] = useState("");
  const [exitCharges, setExitCharges] = useState("");
  const [exitNotes, setExitNotes] = useState("");
  const [exitReason, setExitReason] = useState("MANUAL_EXIT");
  const [managementMode, setManagementMode] = useState<"exit" | "add">("exit");
  const [addDate, setAddDate] = useState(todayDdMmYyyy());
  const [addQuantity, setAddQuantity] = useState("");
  const [addPrice, setAddPrice] = useState("");
  const [addCharges, setAddCharges] = useState("");
  const [addNotes, setAddNotes] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const targetId = selectedProfile || profiles[0]?.portfolio_id || "";
  const positions = overview?.positions ?? [];
  const selectedPosition = positions.find((position) => position.position_id === selectedPositionId) ?? null;
  const selectedDisplayPrice = selectedPosition ? prices[selectedPosition.symbol]?.price ?? selectedPosition.last_close : null;
  const displayedOpenPnl = positions.reduce((total, position) => total + (portfolioPnl(position, prices[position.symbol]?.price ?? position.last_close) ?? 0), 0);
  const totalEquity = (overview?.summary.capital ?? 0) + (overview?.summary.booked_pnl ?? 0) + displayedOpenPnl;

  useEffect(() => {
    if (!selectedPosition) return;
    setExitQuantity("");
    setExitPrice(selectedDisplayPrice === null || selectedDisplayPrice === undefined ? "" : String(selectedDisplayPrice));
    setExitCharges("");
    setExitDate(todayDdMmYyyy());
    setExitNotes("");
    setAddDate(todayDdMmYyyy()); setAddQuantity(""); setAddPrice(selectedDisplayPrice === null || selectedDisplayPrice === undefined ? "" : String(selectedDisplayPrice)); setAddCharges(""); setAddNotes("");
    setFormError(null);
  }, [selectedPosition?.position_id]);

  if (!activeProfile) return <section className="mx-auto max-w-xl rounded-xl border p-6" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Private capital record</p><h2 className="mt-1 text-2xl font-bold">Portfolio Overview</h2>
    <p className="mt-2 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Each Portfolio is separate and opens only with its own password. Trade Plans stay separate until you record an actual entry.</p>
    <div className="mt-5 flex gap-2"><button type="button" onClick={() => setMode("unlock")} disabled={!profiles.length} className="min-h-10 rounded-lg px-4 text-sm font-semibold disabled:opacity-40" style={{ backgroundColor: mode === "unlock" ? "var(--accent-dim)" : "transparent" }}>Unlock Portfolio</button><button type="button" onClick={() => setMode("create")} className="min-h-10 rounded-lg px-4 text-sm font-semibold" style={{ backgroundColor: mode === "create" ? "var(--accent-dim)" : "transparent" }}>Create Portfolio</button></div>
    {mode === "create" ? <form onSubmit={(event) => { event.preventDefault(); onCreate(name, password, Number(capital)); }} className="mt-5 space-y-3"><Field label="Portfolio name" type="text" value={name} onChange={setName} hint="For example: Jaimin — Core Capital" /><Field label="Starting capital (₹)" value={capital} onChange={setCapital} /><Field label="Portfolio password" type="password" value={password} onChange={setPassword} hint="At least 8 characters. It is not stored as plain text." /><button disabled={busy || !name.trim() || password.length < 8 || Number(capital) <= 0} className="min-h-11 w-full rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy ? "Creating…" : "Create and unlock"}</button></form> : <form onSubmit={(event) => { event.preventDefault(); if (targetId) onUnlock(targetId, unlockPassword); }} className="mt-5 space-y-3"><label className="block"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Portfolio</span><select value={targetId} onChange={(event) => setSelectedProfile(event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}>{profiles.map((profile) => <option key={profile.portfolio_id} value={profile.portfolio_id}>{profile.name}</option>)}</select></label><Field label="Password" type="password" value={unlockPassword} onChange={setUnlockPassword} /><button disabled={busy || !targetId || !unlockPassword} className="min-h-11 w-full rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy ? "Unlocking…" : "Unlock Portfolio"}</button></form>}
  </section>;

  const submitExit = async (event: React.FormEvent) => {
    event.preventDefault();
    const isoDate = toIsoDate(exitDate);
    const quantity = Number(exitQuantity);
    const price = Number(exitPrice);
    if (!selectedPosition) return;
    if (!isoDate) return setFormError("Use DD-MM-YYYY for the booking date.");
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > selectedPosition.quantity) return setFormError(`Enter a whole quantity from 1 to ${selectedPosition.quantity}.`);
    if (!Number.isFinite(price) || price <= 0) return setFormError("Enter a valid booking price.");
    setFormError(null);
    const charges = Number(exitCharges || 0);
    if (!Number.isFinite(charges) || charges < 0) return setFormError("Charges cannot be negative.");
    await onPartialExit(selectedPosition.position_id, { exited_on: isoDate, quantity, exit_price: price, charges, exit_reason: exitReason, notes: exitNotes.trim() || null });
  };
  const submitAddition = async (event: React.FormEvent) => {
    event.preventDefault();
    const isoDate = toIsoDate(addDate); const quantity = Number(addQuantity); const price = Number(addPrice); const charges = Number(addCharges || 0);
    if (!selectedPosition) return;
    if (!isoDate) return setFormError("Use DD-MM-YYYY for the purchase date.");
    if (!Number.isInteger(quantity) || quantity < 1) return setFormError("Enter a whole purchase quantity of at least 1.");
    if (!Number.isFinite(price) || price <= 0) return setFormError("Enter a valid purchase price.");
    if (!Number.isFinite(charges) || charges < 0) return setFormError("Charges cannot be negative.");
    setFormError(null);
    await onAddShares(selectedPosition.position_id, { added_on: isoDate, quantity, entry_price: price, charges, notes: addNotes.trim() || null });
  };

  return <section className="space-y-5">
    <header className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Private capital record</p><h2 className="mt-1 text-2xl font-bold">{activeProfile.name}</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Record actual entries from Trade Plans; manage every partial or full exit here.</p></div><div className="flex gap-2"><button type="button" onClick={onRefreshPrices} disabled={pricesRefreshing || !positions.length} className="min-h-11 rounded-lg px-4 text-sm font-semibold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{pricesRefreshing ? "Refreshing…" : "Refresh prices"}</button><button type="button" onClick={onLock} className="min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Lock Portfolio</button></div></header>
    <p className="rounded-lg border px-3 py-2 text-xs" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)", color: "var(--text-secondary)" }}>Prices refresh only when you press the button. Nothing keeps running in the background.</p>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6"><Metric label="Total capital" value={money(overview?.summary.capital)} /><Metric label="Deployed" value={money(overview?.summary.deployed)} /><Metric label="Free cash" value={money(overview?.summary.free_cash)} tone="up" /><Metric label="Realised P&L" value={money(overview?.summary.booked_pnl)} tone={(overview?.summary.booked_pnl ?? 0) >= 0 ? "up" : "down"} /><Metric label="Open P&L" value={money(displayedOpenPnl)} tone={displayedOpenPnl >= 0 ? "up" : "down"} /><Metric label="Indicative equity" value={money(totalEquity)} tone={totalEquity >= (overview?.summary.capital ?? 0) ? "up" : "down"} /></div>
    <section className="rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><header className="border-b px-4 py-3" style={{ borderColor: "var(--border)" }}><h3 className="font-semibold">Open positions</h3><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{overview?.summary.position_count ?? 0} recorded position{overview?.summary.position_count === 1 ? "" : "s"} · Current price is live only after manual refresh; otherwise it is the latest confirmed close.</p></header><div className="overflow-x-auto"><table className="w-full min-w-[1050px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr><th className="px-3 py-3">Stock</th><th className="px-3 py-3">Current price</th><th className="px-3 py-3">Remaining</th><th className="px-3 py-3">Entry / Stop</th><th className="px-3 py-3">Booked P&amp;L</th><th className="px-3 py-3">Open P&amp;L</th><th className="px-3 py-3">Action</th></tr></thead><tbody>{positions.map((position) => { const display = prices[position.symbol]; const current = display?.price ?? position.last_close; const pnl = portfolioPnl(position, current); return <tr key={position.position_id} className="border-t" style={{ borderColor: "var(--border)", backgroundColor: selectedPosition?.position_id === position.position_id ? "var(--accent-dim)" : "transparent" }}><td className="px-3 py-3 font-mono font-bold">{position.symbol}<span className="mt-1 block font-sans text-xs font-normal" style={{ color: "var(--text-secondary)" }}>{position.direction} · opened {fmtDate(position.opened_on)}</span></td><td className="px-3 py-3 tabular-nums">{money(current)}<span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>{display?.live ? `Live${display.asOf ? ` · ${display.asOf}` : ""}` : `Close · ${fmtDate(position.last_close_as_of)}`}</span></td><td className="px-3 py-3 font-semibold tabular-nums">{position.quantity}</td><td className="px-3 py-3 tabular-nums">{money(position.entry_price)}<span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>Stop {money(position.stop_loss)}</span></td><td className="px-3 py-3 font-semibold tabular-nums" style={{ color: position.booked_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(position.booked_pnl)}</td><td className="px-3 py-3 font-semibold tabular-nums" style={{ color: (pnl ?? 0) >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(pnl)}</td><td className="px-3 py-3"><button type="button" onClick={() => setSelectedPositionId(position.position_id)} className="min-h-10 rounded-lg border px-3 text-xs font-semibold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Manage</button></td></tr>; })}{!positions.length ? <tr><td colSpan={7} className="px-3 py-10 text-center" style={{ color: "var(--text-secondary)" }}>No actual positions in this Portfolio yet. Use Trade Plans, then choose “Save as open position”.</td></tr> : null}</tbody></table></div></section>
    {selectedPosition ? <section className="rounded-xl border p-4" style={{ borderColor: "var(--accent-up)", backgroundColor: "var(--surface)" }}><div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Position management</p><h3 className="mt-1 text-xl font-bold">{selectedPosition.symbol}</h3><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Remaining: {selectedPosition.quantity} · Average entry {money(selectedPosition.entry_price)} · Current {money(selectedDisplayPrice)}</p></div><div className="flex gap-2"><p className="self-center text-sm font-semibold tabular-nums" style={{ color: selectedPosition.booked_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>Booked: {money(selectedPosition.booked_pnl)}</p><button type="button" onClick={() => setSelectedPositionId("")} className="min-h-10 rounded-lg border px-3 text-xs font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>Close</button></div></div><div className="mt-4 flex gap-2"><button type="button" onClick={() => setManagementMode("exit")} className="min-h-10 rounded-lg px-4 text-sm font-semibold" style={{ backgroundColor: managementMode === "exit" ? "var(--accent-dim)" : "transparent" }}>Book exit</button><button type="button" onClick={() => setManagementMode("add")} className="min-h-10 rounded-lg px-4 text-sm font-semibold" style={{ backgroundColor: managementMode === "add" ? "var(--accent-dim)" : "transparent" }}>Add shares</button></div>{managementMode === "exit" ? <form onSubmit={(event) => void submitExit(event)} className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-6"><Field label="Booking date" type="text" value={exitDate} onChange={setExitDate} hint="DD-MM-YYYY" /><Field label={`Quantity (max ${selectedPosition.quantity})`} value={exitQuantity} onChange={setExitQuantity} /><Field label="Exit price (₹)" value={exitPrice} onChange={setExitPrice} /><Field label="Charges (₹)" value={exitCharges} onChange={setExitCharges} /><Field label="Notes" type="text" value={exitNotes} onChange={setExitNotes} hint="Optional" /><div className="flex flex-col justify-end"><button disabled={busy || !exitQuantity || !exitPrice} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy ? "Saving…" : "Record booking"}</button></div></form> : <form onSubmit={(event) => void submitAddition(event)} className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-6"><Field label="Purchase date" type="text" value={addDate} onChange={setAddDate} hint="DD-MM-YYYY" /><Field label="Quantity to add" value={addQuantity} onChange={setAddQuantity} /><Field label="Purchase price (₹)" value={addPrice} onChange={setAddPrice} /><Field label="Charges (₹)" value={addCharges} onChange={setAddCharges} /><Field label="Notes" type="text" value={addNotes} onChange={setAddNotes} hint="Optional" /><div className="flex flex-col justify-end"><button disabled={busy || !addQuantity || !addPrice} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy ? "Saving…" : "Add shares"}</button></div></form>}{formError ? <p role="alert" className="mt-3 text-sm font-medium" style={{ color: "var(--down-text)" }}>{formError}</p> : null}{selectedPosition.exits.length ? <div className="mt-4 overflow-x-auto border-t pt-4" style={{ borderColor: "var(--border)" }}><p className="mb-2 text-sm font-semibold">Exit history · average exit {money(selectedPosition.average_exit_price)}</p><table className="w-full min-w-[620px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr><th className="py-2">Date</th><th className="py-2">Qty</th><th className="py-2">Exit</th><th className="py-2">Charges</th><th className="py-2">Net P&amp;L</th><th className="py-2">Notes</th></tr></thead><tbody>{selectedPosition.exits.map((exit) => <tr key={exit.exit_id} className="border-t" style={{ borderColor: "var(--border)" }}><td className="py-2">{fmtDate(exit.exited_on)}</td><td className="py-2">{exit.quantity}</td><td className="py-2 tabular-nums">{money(exit.exit_price)}</td><td className="py-2 tabular-nums">{money(exit.charges)}</td><td className="py-2 font-semibold tabular-nums" style={{ color: exit.realised_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(exit.realised_pnl)}</td><td className="py-2">{exit.notes || "—"}</td></tr>)}</tbody></table></div> : null}</section> : null}
  </section>;
}

function WatchlistBoard({ data, selectedList, selectedSymbol, onOpen, newListName, onNewListNameChange, onCreateList, creatingList }: { data: WatchlistDeskData; selectedList: string; selectedSymbol: string | null; onOpen: (listId: string, symbol: string) => void; newListName: string; onNewListNameChange: (value: string) => void; onCreateList: (event: React.FormEvent) => void; creatingList: boolean }) {
  const cards = data.lists.map((list) => ({ list, items: data.items.filter((item) => item.lists.some((entry) => entry.list_id === list.list_id)) }));
  return <section aria-label="Watchlist Board" className="space-y-3"><div className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Watchlist Board</p><h2 className="mt-1 text-xl font-bold">Your saved lists</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Choose any stock to open its saved research chart below.</p></div><div className="flex flex-wrap items-end justify-end gap-3"><p className="pb-2 text-xs" style={{ color: "var(--text-secondary)" }}>{data.items.length} saved stocks</p><form onSubmit={onCreateList} className="flex flex-wrap items-end gap-2"><label className="block"><span className="sr-only">New watchlist name</span><input value={newListName} onChange={(event) => onNewListNameChange(event.target.value)} maxLength={48} required placeholder="New watchlist name" className="min-h-11 w-52 rounded-lg border px-3 text-sm outline-none focus-visible:ring-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)", outlineColor: "var(--accent-up)" }} /></label><button type="submit" disabled={creatingList || !newListName.trim()} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{creatingList ? "Creating…" : "New watchlist"}</button></form></div></div><div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">{cards.map(({ list, items }) => <section key={list.list_id} className="min-w-0 rounded-xl border" style={{ borderColor: selectedList === list.list_id ? "var(--accent-up)" : "var(--border)", backgroundColor: "var(--surface)" }}><header className="flex items-center justify-between gap-3 border-b px-4 py-3" style={{ borderColor: "var(--border)" }}><button type="button" onClick={() => items[0] && onOpen(list.list_id, items[0].symbol)} disabled={!items.length} className="min-h-11 text-left text-sm font-bold disabled:opacity-50">{list.name}</button><span className="text-xs" style={{ color: "var(--text-secondary)" }}>{items.length} stocks</span></header>{items.length ? <div>{items.slice(0, 5).map((item) => <button key={item.symbol} type="button" onClick={() => onOpen(list.list_id, item.symbol)} aria-pressed={selectedSymbol === item.symbol} className="flex min-h-14 w-full items-center justify-between gap-3 border-b px-4 py-2 text-left transition-opacity hover:opacity-80 focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--border)", backgroundColor: selectedSymbol === item.symbol ? "var(--accent-dim)" : "transparent", outlineColor: "var(--accent-up)" }}><span className="min-w-0"><span className="block font-mono text-sm font-bold">{item.symbol}</span><span className="mt-1 block truncate text-xs" style={{ color: "var(--text-secondary)" }}>{item.flags.map((flag) => flag.label).join(", ") || item.notes || "Manual watchlist"}</span></span><span className="shrink-0 text-right text-xs font-semibold tabular-nums">{money(item.last_close)}<span className="mt-1 block text-[10px] font-normal" style={{ color: "var(--text-secondary)" }}>{fmtDate(item.last_close_as_of)}</span></span></button>)}{items.length > 5 ? <button type="button" onClick={() => onOpen(list.list_id, items[0].symbol)} className="min-h-11 w-full px-4 text-left text-xs font-semibold" style={{ color: "var(--accent-up-text)" }}>View all {items.length} stocks</button> : null}</div> : <p className="px-4 py-7 text-sm" style={{ color: "var(--text-secondary)" }}>No saved stocks in this list.</p>}</section>)}</div></section>;
}

function TradingWorkspace({ symbol, item, onPlanPosition, onOpenWatchlists }: { symbol: string | null; item: WatchlistDeskData["items"][number] | null; onPlanPosition: () => void; onOpenWatchlists: () => void }) {
  return <section className="overflow-hidden rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><header className="flex flex-wrap items-start justify-between gap-4 border-b px-5 py-4" style={{ borderColor: "var(--border)" }}><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Trading Workspace</p><h2 className="mt-1 font-mono text-2xl font-bold">{symbol ?? "Choose a stock"}</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>One selected research chart only. It keeps the workspace fast and focused.</p></div><div className="flex flex-wrap gap-2"><button type="button" onClick={onOpenWatchlists} className="min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Open Watchlist Board</button><button type="button" onClick={onPlanPosition} disabled={!symbol} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Plan position</button></div></header>{symbol ? <><SelectedResearchChart symbol={symbol} /><footer className="flex flex-wrap items-center justify-between gap-3 border-t px-5 py-3 text-sm" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}><span>{item ? `${money(item.last_close)} · confirmed close ${fmtDate(item.last_close_as_of)}` : "Selected from research"}</span><span>Saved chart drawings stay available here.</span></footer></> : <div className="grid min-h-[520px] place-items-center p-8 text-center text-sm" style={{ color: "var(--text-secondary)" }}>Open a stock from Watchlist Board to start a focused review.</div>}</section>;
}

function JournalPerformanceView({ snapshot, onOpenChart, onOpenTracker }: { snapshot: WatchlistDeskData["tracker_import"]; onOpenChart: (symbol: string) => void; onOpenTracker: () => void }) {
  if (!snapshot) return <section className="rounded-xl border p-6" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="text-xl font-bold">Journal &amp; Performance</h2><p className="mt-2 max-w-2xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Import your Trading Tracker workbook first to view its journal, completed-trade performance and charges in TradON.</p><button type="button" onClick={onOpenTracker} className="mt-5 min-h-11 rounded-lg px-4 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Open Tracker</button></section>;
  const data = snapshot.snapshot;
  const performance = data.performance;
  return <section className="space-y-5"><header><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Imported tracker snapshot</p><h2 className="mt-1 text-2xl font-bold">Journal &amp; Performance</h2><p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>{snapshot.source_filename} · imported {fmtDate(snapshot.imported_at)}</p></header><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Metric label="Completed trades" value={String(performance.total_trades ?? "—")} /><Metric label="Win rate" value={performance.win_rate === null ? "—" : `${performance.win_rate ?? "—"}%`} /><Metric label="Net P&L" value={money(asNumber(performance.net_pnl))} tone={(asNumber(performance.net_pnl) ?? 0) >= 0 ? "up" : "down"} /><Metric label="Profit factor" value={performance.profit_factor === null ? "—" : String(performance.profit_factor ?? "—")} /></div><TrackerTable title="Trade Journal" rows={data.trade_journal} columns={[{ key: "Date", label: "Date", date: true }, { key: "Symbol", label: "Stock" }, { key: "Segment", label: "Segment" }, { key: "Direction", label: "Direction" }, { key: "Net P&L (₹)", label: "Net P&L", money: true }, { key: "Setup / Strategy", label: "Setup" }, { key: "Notes & Lessons", label: "Notes" }]} onOpenChart={onOpenChart} /></section>;
}

function TradeGateRecommendation({ gate, gcdSummary, directionAligned }: { gate: TradeGateData; gcdSummary: { status: "PASS" | "FAIL" | "NOT_CHECKED"; direction: "BULLISH" | "BEARISH" | null; detail: string } | null; directionAligned: boolean }) {
  const side = gate.technical_bias === "BULLISH" ? "LONG" : gate.technical_bias === "BEARISH" ? "SHORT" : null;
  const levels = gate.trade_levels;
  const tone = side === "SHORT" ? "var(--down-text)" : side === "LONG" ? "var(--accent-up-text)" : "var(--text-secondary)";
  return <section className="mt-4 rounded-lg border p-4" style={{ borderColor: directionAligned ? "var(--accent-up)" : "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex flex-wrap items-center justify-between gap-2"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--text-secondary)" }}>Automatic setup view</p><h3 className="mt-1 text-lg font-bold" style={{ color: tone }}>{side ? `${side} setup ${directionAligned ? "aligned" : "under review"}` : "No directional setup"}</h3></div><span className="rounded-full border px-3 py-2 text-xs font-bold" style={{ borderColor: tone, color: tone }}>{gate.technical_bias} structure</span></div><p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>{gcdSummary?.detail ?? "Load GCD evidence to compare cycle direction."}</p><div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-5"><Metric label="Entry reference" value={money(levels.entry)} /><Metric label={side === "SHORT" ? "Invalidation" : "Stop reference"} value={money(levels.stop)} tone={side === "SHORT" ? "down" : "default"} /><Metric label="2R reference" value={money(levels.target)} tone={side === "SHORT" ? "down" : "up"} /><Metric label="Support" value={money(levels.support)} /><Metric label="Resistance" value={money(levels.resistance)} /></div><p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>Levels are daily-data references, not an automatic trade call. Confirm the chart, liquidity and your stop before recording any position.</p></section>;
}

function TradeGatePanel({ profile, token, defaultSymbol, onPlan }: { profile: PortfolioProfile | null; token: string | null; defaultSymbol: string | null; onPlan: (suggestion: { symbol: string; direction: "LONG" | "SHORT"; entry_price: number; stop_loss: number; target_price: number }) => void }) {
  const [symbol, setSymbol] = useState(defaultSymbol ?? "");
  const [gate, setGate] = useState<TradeGateData | null>(null);
  const [gcdSummary, setGcdSummary] = useState<{ status: "PASS" | "FAIL" | "NOT_CHECKED"; direction: "BULLISH" | "BEARISH" | null; detail: string } | null>(null);
  const [manual, setManual] = useState<Record<string, "PASS" | "FAIL" | "NOT_CHECKED">>({});
  const [notes, setNotes] = useState(""); const [setup, setSetup] = useState(""); const [busy, setBusy] = useState(false); const [message, setMessage] = useState<string | null>(null);
  useEffect(() => { if (!symbol && defaultSymbol) setSymbol(defaultSymbol); }, [defaultSymbol, symbol]);
  async function loadGate(nextSymbol = symbol) {
    if (!profile || !token || !nextSymbol) return;
    try {
      setBusy(true);
      const [gateResult, gcdResult] = await Promise.allSettled([getPortfolioTradeGate(profile.portfolio_id, token, nextSymbol), getGcdCycleReport(nextSymbol)]);
      if (gateResult.status === "rejected") throw gateResult.reason;
      const data = gateResult.value;
      setGate(data); setManual(data.saved_review?.checklist ?? {}); setNotes(data.saved_review?.notes ?? ""); setSetup(data.saved_review?.setup ?? "");
      if (gcdResult.status === "fulfilled") {
        const cycle = gcdResult.value.selected_cycle;
        const aligned = gcdResult.value.seasonality_confirmation.status === "ALIGNED";
        const activeOrNear = cycle.state === "ACTIVE" || cycle.days_to_window <= 30;
        setGcdSummary({ status: activeOrNear && aligned ? "PASS" : "FAIL", direction: cycle.direction === "bullish" ? "BULLISH" : cycle.direction === "bearish" ? "BEARISH" : null, detail: `${cycle.direction} cycle · ${cycle.state === "ACTIVE" ? "active now" : `${cycle.days_to_window} days away`} · ${cycle.win_rate_pct}% historical win · seasonality ${gcdResult.value.seasonality_confirmation.status.toLowerCase()}.` });
      } else setGcdSummary({ status: "NOT_CHECKED", direction: null, detail: "GCD evidence is unavailable for this stock yet." });
      setMessage(null);
    }
    catch (cause) { setMessage(cause instanceof ApiError ? cause.message : "Could not load the Trade Gate."); }
    finally { setBusy(false); }
  }
  const checks = (gate?.checks ?? []).map((check) => check.key === "gcd_seasonality" && gcdSummary ? { ...check, source: "automatic" as const, status: gcdSummary.status, detail: gcdSummary.detail } : check.source === "manual" ? { ...check, status: manual[check.key] ?? check.status } : check);
  const technicalDirection = gate?.technical_bias === "BULLISH" ? "LONG" : gate?.technical_bias === "BEARISH" ? "SHORT" : null;
  const cycleDirection = gcdSummary?.direction === "BULLISH" ? "LONG" : gcdSummary?.direction === "BEARISH" ? "SHORT" : null;
  const directionAligned = Boolean(technicalDirection && cycleDirection && technicalDirection === cycleDirection && gcdSummary?.status === "PASS");
  const liquid = checks.find((check) => check.key === "volume_liquidity")?.status === "PASS";
  const decision: "SEND_TO_TRADE_PLAN" | "WATCH" | "DO_NOT_TRADE" = directionAligned && liquid ? "SEND_TO_TRADE_PLAN" : technicalDirection === "SHORT" && cycleDirection === "LONG" ? "DO_NOT_TRADE" : "WATCH";
  async function save() { if (!profile || !token || !gate) return; try { setBusy(true); await savePortfolioTradeGate(profile.portfolio_id, token, { symbol: gate.symbol, setup: setup.trim() || null, decision, checklist: Object.fromEntries(checks.map((check) => [check.key, check.status])), notes: notes.trim() || null, reviewed_on: new Date().toISOString().slice(0, 10) }); setMessage("Trade Gate review saved."); } catch (cause) { setMessage(cause instanceof ApiError ? cause.message : "Could not save this review."); } finally { setBusy(false); } }
  if (!profile || !token) return <section className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Disciplined review</p><h2 className="mt-1 text-xl font-bold">Trade Gate</h2><p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>Unlock your Portfolio Overview first to save strict Trade Gate reviews.</p><Link href="/portfolio-overview" className="mt-4 inline-flex min-h-11 items-center rounded-lg px-4 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Open Portfolio Overview</Link></section>;
  return <section className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Disciplined review</p><h2 className="mt-1 text-xl font-bold">Trade Gate</h2><p className="mt-1 max-w-2xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Automatic checks use locally stored daily data. You must complete the manual checks; this never sends an order or a Telegram message.</p></div><span className="rounded-full px-3 py-2 text-xs font-bold" style={{ backgroundColor: decision === "DO_NOT_TRADE" ? "color-mix(in srgb, var(--down-text) 18%, transparent)" : "var(--accent-dim)", color: decision === "DO_NOT_TRADE" ? "var(--down-text)" : "var(--accent-up-text)" }}>{decision === "SEND_TO_TRADE_PLAN" ? "ELIGIBLE FOR REVIEW" : decision.replaceAll("_", " ")}</span></div><div className="mt-4 grid gap-3 lg:grid-cols-[minmax(0,1fr)_auto]"><SymbolSearch showLabel onSelect={(picked) => { setSymbol(picked); void loadGate(picked); }} /> <button type="button" onClick={() => void loadGate()} disabled={busy || !symbol} className="min-h-11 self-end rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy ? "Checking…" : "Refresh Gate"}</button></div>{gate ? <><p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>Last close: {money(gate.last_close)} · as of {fmtDate(gate.as_of)} · manual refresh only.</p><TradeGateRecommendation gate={gate} gcdSummary={gcdSummary} directionAligned={directionAligned} /><div className="mt-4 grid gap-3 lg:grid-cols-2">{checks.map((check) => <div key={check.key} className="rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex items-start justify-between gap-3"><div><p className="text-sm font-semibold">{check.label}</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{check.detail}</p></div>{check.source === "automatic" ? <span className="text-xs font-bold" style={{ color: check.status === "PASS" ? "var(--accent-up-text)" : check.status === "FAIL" ? "var(--down-text)" : "var(--text-secondary)" }}>{check.status.replaceAll("_", " ")}</span> : <select aria-label={`${check.label} status`} value={check.status} onChange={(event) => setManual((current) => ({ ...current, [check.key]: event.target.value as "PASS" | "FAIL" | "NOT_CHECKED" }))} className="min-h-10 rounded-lg border px-2 text-xs font-semibold" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}><option value="NOT_CHECKED">Not checked</option><option value="PASS">Pass</option><option value="FAIL">Fail</option></select>}</div></div>)}</div><div className="mt-4 grid gap-3 lg:grid-cols-2"><Field label="Setup name (optional)" type="text" value={setup} onChange={setSetup} /><label className="block"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Review notes</span><input value={notes} onChange={(event) => setNotes(event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} placeholder="Reason, invalidation or news risk" /></label></div><div className="mt-4 flex flex-wrap gap-2"><button type="button" onClick={() => void save()} disabled={busy} className="min-h-11 rounded-lg border px-4 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Save review</button><button type="button" onClick={() => onPlan({ symbol: gate.symbol, direction: technicalDirection ?? "LONG", entry_price: gate.trade_levels.entry ?? gate.last_close ?? 0, stop_loss: gate.trade_levels.stop ?? gate.last_close ?? 0, target_price: gate.trade_levels.target ?? gate.last_close ?? 0 })} disabled={decision !== "SEND_TO_TRADE_PLAN"} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Send to Trade Plan</button></div></> : <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>Choose a stock from search suggestions, then refresh its gate.</p>}{message ? <p className="mt-3 text-sm" role="status" style={{ color: "var(--down-text)" }}>{message}</p> : null}</section>;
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
  const [newListName, setNewListName] = useState("");
  const [selectedFlags, setSelectedFlags] = useState<string[]>([]);
  const [plan, setPlan] = useState<RiskPlanInput>(DEFAULT_PLAN);
  const [positionDate, setPositionDate] = useState(todayDdMmYyyy);
  const [saving, setSaving] = useState(false);
  const [creatingList, setCreatingList] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [activeProfile, setActiveProfile] = useState<PortfolioProfile | null>(null);
  const [portfolioToken, setPortfolioToken] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const chartSection = useRef<HTMLElement>(null);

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
    try {
      const saved = sessionStorage.getItem("jovado-active-portfolio");
      if (!saved) return;
      const profile = JSON.parse(saved) as PortfolioProfile;
      const token = sessionStorage.getItem(`jovado-portfolio:${profile.portfolio_id}`);
      if (profile.portfolio_id && token) { setActiveProfile(profile); setPortfolioToken(token); }
    } catch { /* An invalid local session simply starts locked. */ }
  }, []);
  const visible = useMemo(() => (data?.items ?? []).filter((item) => selectedList === "all" || item.lists.some((list) => list.list_id === selectedList)), [data, selectedList]);
  const selectedItem = data?.items.find((item) => item.symbol === selectedSymbol) ?? null;
  const riskPerShare = Math.abs(plan.entry_price - plan.stop_loss);
  const calculatedQty = riskPerShare > 0 && plan.entry_price > 0 ? plan.sizing_mode === "QUANTITY" ? Math.floor(plan.sizing_value) : plan.sizing_mode === "FIXED_CAPITAL" ? Math.floor(plan.sizing_value / plan.entry_price) : Math.floor(plan.sizing_value / riskPerShare) : 0;
  const rewardRisk = plan.target_price && riskPerShare > 0 ? Math.abs(plan.target_price - plan.entry_price) / riskPerShare : null;
  const validDirection = plan.direction === "LONG" ? plan.stop_loss < plan.entry_price : plan.stop_loss > plan.entry_price;

  function selectStock(next: string) { setSymbol(next); setSelectedSymbol(next); }
  function openBoardStock(listId: string, next: string) {
    setSelectedList(listId);
    selectStock(next);
    window.requestAnimationFrame(() => chartSection.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }
  function planSelectedPosition() {
    if (!selectedSymbol) return;
    const item = data?.items.find((entry) => entry.symbol === selectedSymbol);
    setPlan((current) => ({ ...current, symbol: selectedSymbol, entry_price: current.symbol === selectedSymbol && current.entry_price > 0 ? current.entry_price : item?.last_close ?? 0 }));
    setTab("risk");
  }
  function updatePlan(key: keyof RiskPlanInput, value: string) {
    setPlan((current) => ({ ...current, [key]: ["symbol", "direction", "notes", "sizing_mode", "instrument_type", "expiry_date", "option_side", "setup", "thesis"].includes(key) ? (value === "" && ["expiry_date", "option_side", "setup", "thesis"].includes(key) ? null : value) : value === "" ? (["target_price", "strike_price"].includes(key) ? null : 0) : Number(value) }));
  }
  function toggleFlag(key: string) { setSelectedFlags((current) => current.includes(key) ? current.filter((item) => item !== key) : [...current, key]); }
  async function saveWatchlist(event: React.FormEvent) {
    event.preventDefault();
    if (!symbol) { setNotice("Choose a stock from search suggestions first."); return; }
    try { setSaving(true); await saveDeskWatchlistItem({ symbol, notes: notes.trim() || null, flags: selectedFlags, list_id: destination }); setNotice(`${symbol} saved in the selected list.`); setNotes(""); setSelectedFlags([]); await load(); } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not save this stock."); } finally { setSaving(false); }
  }
  async function createWatchlist(event: React.FormEvent) {
    event.preventDefault();
    const name = newListName.trim();
    if (!name) return;
    try {
      setCreatingList(true);
      const created = await createDeskWatchlist(name);
      setNewListName("");
      setDestination(created.list_id);
      setSelectedList(created.list_id);
      setNotice(`${created.name} is ready. Add stocks to it from the active list panel.`);
      await load();
    } catch (cause) {
      setNotice(cause instanceof ApiError ? cause.message : "Could not create this watchlist.");
    } finally {
      setCreatingList(false);
    }
  }
  async function savePlan(event: React.FormEvent) {
    event.preventDefault();
    try { setSaving(true); const result = await saveRiskPlan({ ...plan, target_price: plan.target_price || null, strike_price: plan.strike_price || null, expiry_date: plan.expiry_date || null, option_side: plan.option_side || null, setup: plan.setup || null, thesis: plan.thesis || null, notes: plan.notes || null }); setNotice(`${result.symbol}: quantity ${result.quantity}, maximum loss ${money(result.maximum_loss)}.`); await load(); } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not save the risk plan."); } finally { setSaving(false); }
  }
  async function savePosition(event: React.FormEvent) {
    event.preventDefault();
    const openedOn = toIsoDate(positionDate);
    if (!openedOn) { setNotice("Opened-on date must use DD-MM-YYYY."); return; }
    if (!activeProfile || !portfolioToken) { setNotice("Open Portfolio Overview and unlock the Portfolio before recording an actual position."); return; }
    try { setSaving(true); await savePortfolioPosition(activeProfile.portfolio_id, portfolioToken, { symbol: plan.symbol, direction: plan.direction, opened_on: openedOn, entry_price: plan.entry_price, quantity: calculatedQty, stop_loss: plan.stop_loss, target_price: plan.target_price || null, instrument_type: plan.instrument_type, expiry_date: plan.expiry_date || null, strike_price: plan.strike_price || null, option_side: plan.option_side || null, lot_size: plan.lot_size, setup: plan.setup || null, thesis: plan.thesis || null, notes: plan.notes || null }); setNotice(`${plan.symbol} is now recorded in ${activeProfile.name}.`); } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not record this position."); } finally { setSaving(false); }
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
    <header className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Personal trading workspace</p><h1 className="mt-1 font-[family-name:var(--font-heading)] text-3xl font-bold">Watchlist &amp; Portfolio Desk</h1><p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Private lists, saved research charts, risk-based quantity and protected Portfolio records. TradON never places a broker order.</p></div><Link href="/research/stock-profile" className="inline-flex min-h-11 items-center rounded-lg border px-4 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>Open research</Link></header>
    <div className="flex flex-wrap gap-2" role="tablist" aria-label="Watchlist Desk section">{tabButton("watchlist", "Watchlist Board")}{tabButton("risk", "Trade Plans")}{tabButton("positions", "Legacy Position Ledger")}{tabButton("journal", "Journal & Performance")}{tabButton("tracker", "Tracker")}</div>
    {notice ? <p role="status" className="rounded-lg border px-4 py-3 text-sm" style={{ borderColor: "var(--accent-up)", backgroundColor: "var(--accent-dim)", color: "var(--text-primary)" }}>{notice}</p> : null}
    {error ? <section className="rounded-xl border p-5" role="alert" style={{ borderColor: "var(--down-text)" }}><p style={{ color: "var(--down-text)" }}>{error}</p><button type="button" onClick={() => void load()} className="mt-3 min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--down-text)", color: "var(--down-text)" }}>Try again</button></section> : null}
    {!data && !error ? <div className="h-72 animate-pulse rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} /> : null}

    {data && tab === "watchlist" ? (
      <section className="space-y-5"><WatchlistBoard data={data} selectedList={selectedList} selectedSymbol={selectedSymbol} onOpen={openBoardStock} newListName={newListName} onNewListNameChange={setNewListName} onCreateList={createWatchlist} creatingList={creatingList} />
      <section ref={chartSection} className="overflow-hidden rounded-xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <div className="grid min-h-[700px] lg:grid-cols-[minmax(0,1fr)_340px]">
          <section className="min-w-0 border-b lg:border-b-0 lg:border-r" style={{ borderColor: "var(--border)" }}>
            <div className="flex flex-wrap items-start justify-between gap-3 border-b px-4 py-3" style={{ borderColor: "var(--border)" }}>
              <div><h2 className="font-mono text-xl font-bold">{selectedSymbol ?? "Choose a stock"}</h2><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Research chart with your saved levels, notes and arrows.</p></div>
              {selectedItem ? <div className="text-right"><p className="font-semibold tabular-nums">{money(selectedItem.last_close)}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Confirmed close · {fmtDate(selectedItem.last_close_as_of)}</p></div> : null}
            </div>
            {selectedSymbol ? <SelectedResearchChart symbol={selectedSymbol} /> : <div className="grid min-h-[520px] place-items-center p-8 text-center text-sm" style={{ color: "var(--text-secondary)" }}>Choose a stock from the list to open its chart.</div>}
            <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3" style={{ borderColor: "var(--border)" }}>
              <p className="text-xs" style={{ color: "var(--text-secondary)" }}>Only this selected chart loads, so the desk stays light on your Mac.</p>
              <div className="flex flex-wrap gap-2"><button type="button" onClick={planSelectedPosition} disabled={!selectedSymbol} className="min-h-11 rounded-lg border px-4 text-sm font-semibold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Plan position</button><Link href={selectedSymbol ? `/research/stock-profile/${encodeURIComponent(selectedSymbol)}` : "/research/stock-profile"} className="inline-flex min-h-11 items-center rounded-lg px-4 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Full research</Link></div>
            </div>
          </section>
          <aside className="min-w-0">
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
        </div>
      </section></section>
    ) : null}


    {data && tab === "positions" && activeProfile && portfolioToken ? <PortfolioTelegramSharing key={activeProfile.portfolio_id} portfolioId={activeProfile.portfolio_id} token={portfolioToken} /> : null}
    {data && tab === "journal" ? <WatchlistPerformanceCentre profile={activeProfile} token={portfolioToken} /> : null}

    {data && tab === "tracker" ? <section className="space-y-5"><TradeGatePanel profile={activeProfile} token={portfolioToken} defaultSymbol={selectedSymbol} onPlan={(suggestion) => { setPlan((current) => ({ ...current, ...suggestion, setup: current.setup || `${suggestion.direction} GCD alignment`, thesis: current.thesis || "Automatic daily structure and GCD alignment. Confirm manually before entry." })); setTab("risk"); }} /><section className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><div className="flex flex-wrap items-start justify-between gap-4"><div><h2 className="text-xl font-bold">Excel Trading Tracker</h2><p className="mt-1 max-w-2xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Optional reference import. Your new Portfolio records, trade gate, performance and journal work without importing a workbook again.</p></div><div><input ref={fileInput} id="tracker-file" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" className="sr-only" onChange={(event) => void uploadTracker(event.target.files?.[0])} /><label htmlFor="tracker-file" className="inline-flex min-h-11 cursor-pointer items-center rounded-lg px-4 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)", opacity: uploading ? 0.55 : 1 }}>{uploading ? "Importing…" : "Import Excel tracker"}</label></div></div>{data.tracker_import ? <p className="mt-4 text-xs" style={{ color: "var(--text-secondary)" }}>Current snapshot: {data.tracker_import.source_filename} · imported {fmtDate(data.tracker_import.imported_at)}</p> : <p className="mt-4 rounded-lg border px-3 py-3 text-sm" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>No tracker imported yet. Choose your .xlsx file above.</p>}</section>{data.tracker_import ? <TrackerView data={data.tracker_import.snapshot} onOpenChart={openImportedChart} /> : null}</section> : null}

    {data && tab === "risk" ? <RiskPlanPanel plan={plan} updatePlan={updatePlan} selectStock={selectStock} saving={saving} calculatedQty={calculatedQty} riskPerShare={riskPerShare} rewardRisk={rewardRisk} validDirection={validDirection} savePlan={savePlan} activeProfile={activeProfile} positionDate={positionDate} setPositionDate={setPositionDate} savePosition={savePosition} /> : null}

    {data && tab === "positions" ? <section className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]"><div className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="text-lg font-bold">Open positions</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Manual records only. Latest local daily close is shown when available.</p><div className="mt-4 overflow-x-auto"><table className="w-full min-w-[700px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr className="border-b" style={{ borderColor: "var(--border)" }}><th className="px-3 py-3">Stock</th><th className="px-3 py-3">Opened</th><th className="px-3 py-3">Entry / Stop</th><th className="px-3 py-3">Quantity</th><th className="px-3 py-3">Last close</th><th className="px-3 py-3">Open P&amp;L*</th></tr></thead><tbody>{data.positions.map((position) => { const pnl = position.last_close === null ? null : (position.direction === "LONG" ? position.last_close - position.entry_price : position.entry_price - position.last_close) * position.quantity; return <tr key={position.position_id} className="border-b" style={{ borderColor: "var(--border)" }}><td className="px-3 py-3 font-mono font-bold">{position.symbol}<span className="mt-1 block font-sans text-xs font-normal" style={{ color: "var(--text-secondary)" }}>{position.direction}</span></td><td className="px-3 py-3">{fmtDate(position.opened_on)}</td><td className="px-3 py-3 tabular-nums">{money(position.entry_price)}<span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>Stop {money(position.stop_loss)}</span></td><td className="px-3 py-3 tabular-nums">{position.quantity}</td><td className="px-3 py-3 tabular-nums">{money(position.last_close)}<span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>{fmtDate(position.last_close_as_of)}</span></td><td className="px-3 py-3 font-semibold tabular-nums" style={{ color: pnl === null ? "var(--text-secondary)" : pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{pnl === null ? "Unavailable" : money(pnl)}</td></tr>; })}{data.positions.length === 0 ? <tr><td colSpan={6} className="px-3 py-12 text-center" style={{ color: "var(--text-secondary)" }}>No open positions recorded.</td></tr> : null}</tbody></table></div><p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>*Indicative daily-close view, not live broker P&amp;L.</p></div><form onSubmit={savePosition} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="text-lg font-bold">Record a position</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Uses values currently entered in Risk Planner.</p><div className="mt-4 space-y-3"><p className="rounded-lg border px-3 py-2 text-sm" style={{ borderColor: "var(--border)" }}>{plan.symbol || "Select a stock in Risk Planner first"} · {plan.direction} · Qty {calculatedQty || "—"}</p><Field label="Opened on" type="text" value={positionDate} onChange={setPositionDate} hint="DD-MM-YYYY, for example 08-10-2026." /></div><button disabled={saving || !plan.symbol || !toIsoDate(positionDate) || calculatedQty < 1} className="mt-5 min-h-11 w-full rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{saving ? "Saving…" : "Record open position"}</button></form></section> : null}
  </main>;
}

function WatchlistPerformanceCentre({ profile, token }: { profile: PortfolioProfile | null; token: string | null }) {
  const [performance, setPerformance] = useState<PortfolioPerformance | null>(null);
  const [journalEntries, setJournalEntries] = useState<DailyJournalEntry[]>([]);
  const [journalDate, setJournalDate] = useState(todayDdMmYyyy());
  const [journalText, setJournalText] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const load = async () => { if (!profile || !token) return; try { setBusy(true); const [next, journal] = await Promise.all([getPortfolioPerformance(profile.portfolio_id, token), getPortfolioJournal(profile.portfolio_id, token)]); setPerformance(next); setJournalEntries(journal.entries); } catch (cause) { setMessage(cause instanceof ApiError ? cause.message : "Could not load Performance Centre."); } finally { setBusy(false); } };
  useEffect(() => { void load(); }, [profile?.portfolio_id, token]);
  const save = async () => { if (!profile || !token || !journalText.trim()) return; const entryDate = toIsoDate(journalDate); if (!entryDate) return setMessage("Use DD-MM-YYYY for the review date."); try { setBusy(true); await savePortfolioJournal(profile.portfolio_id, token, { entry_date: entryDate, notes: journalText.trim() }); setJournalText(""); await load(); } catch (cause) { setMessage(cause instanceof ApiError ? cause.message : "Could not save the review."); } finally { setBusy(false); } };
  if (!profile || !token) return <section className="rounded-xl border p-6" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>General &amp; Performance</p><h2 className="mt-1 text-xl font-bold">Performance Centre</h2><p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>Unlock a Portfolio Overview first. Your realised exits and daily reviews stay private to that Portfolio.</p><Link href="/portfolio-overview" className="mt-4 inline-flex min-h-11 items-center rounded-lg px-4 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Open Portfolio Overview</Link></section>;
  if (!performance) return <section className="rounded-xl border p-6" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-sm" style={{ color: "var(--text-secondary)" }}>{busy ? "Loading Performance Centre…" : message || "Performance Centre is ready to load."}</p><button type="button" onClick={() => void load()} className="mt-4 min-h-11 rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Refresh</button></section>;
  return <><PerformanceCentre performance={performance} busy={busy} journalDate={journalDate} setJournalDate={setJournalDate} journalText={journalText} setJournalText={setJournalText} onSaveJournal={() => void save()} journalEntries={journalEntries} />{message ? <p className="mt-3 text-sm" role="status" style={{ color: "var(--down-text)" }}>{message}</p> : null}</>;
}

function RiskPlanPanel({ plan, updatePlan, selectStock, saving, calculatedQty, riskPerShare, rewardRisk, validDirection, savePlan, activeProfile, positionDate, setPositionDate, savePosition }: { plan: RiskPlanInput; updatePlan: (key: keyof RiskPlanInput, value: string) => void; selectStock: (symbol: string) => void; saving: boolean; calculatedQty: number; riskPerShare: number; rewardRisk: number | null; validDirection: boolean; savePlan: (event: React.FormEvent) => Promise<void>; activeProfile: PortfolioProfile | null; positionDate: string; setPositionDate: (value: string) => void; savePosition: (event: React.FormEvent) => Promise<void> }) {
  const isOption = plan.instrument_type === "STOCK_OPTION" || plan.instrument_type === "INDEX_OPTION";
  const sizingLabel = plan.sizing_mode === "QUANTITY" ? "Quantity" : plan.sizing_mode === "FIXED_CAPITAL" ? "Fixed capital (₹)" : "Maximum loss (₹)";
  return <section className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]"><form onSubmit={(event) => void savePlan(event)} className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>Manual calculation only</p><h2 className="mt-1 text-xl font-bold">Trade Plan &amp; Risk</h2><p className="mt-2 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Choose the way you want to size a trade. The plan is a calculation only; it never creates a broker order.</p><div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3"><div><SymbolSearch showLabel onSelect={(picked) => { selectStock(picked); updatePlan("symbol", picked); }} />{plan.symbol ? <p className="mt-2 text-xs font-semibold" style={{ color: "var(--accent-up-text)" }}>Selected: {plan.symbol}</p> : null}</div><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Instrument</span><select value={plan.instrument_type} onChange={(event) => updatePlan("instrument_type", event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}><option value="EQUITY">Equity</option><option value="INDEX">Index</option><option value="FUTURE">Future</option><option value="STOCK_OPTION">Stock option</option><option value="INDEX_OPTION">Index option</option><option value="OTHER">Other</option></select></label><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Direction</span><select value={plan.direction} onChange={(event) => updatePlan("direction", event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}><option value="LONG">Long</option><option value="SHORT">Short</option></select></label><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Sizing method</span><select value={plan.sizing_mode} onChange={(event) => updatePlan("sizing_mode", event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}><option value="QUANTITY">Quantity first</option><option value="FIXED_CAPITAL">Fixed capital</option><option value="MAX_LOSS">Maximum loss</option></select></label><Field label={sizingLabel} value={numberInput(plan.sizing_value)} onChange={(value) => updatePlan("sizing_value", value)} /><Field label="Entry price (₹)" value={numberInput(plan.entry_price)} onChange={(value) => updatePlan("entry_price", value)} /><Field label="Stop loss (₹)" value={numberInput(plan.stop_loss)} onChange={(value) => updatePlan("stop_loss", value)} /><Field label="Target price (₹, optional)" value={numberInput(plan.target_price)} onChange={(value) => updatePlan("target_price", value)} />{isOption ? <><Field label="Expiry date" type="text" value={plan.expiry_date ? fmtDate(plan.expiry_date) : ""} onChange={(value) => updatePlan("expiry_date", toIsoDate(value) ?? "")} hint="DD-MM-YYYY" /><Field label="Strike price (₹)" value={numberInput(plan.strike_price)} onChange={(value) => updatePlan("strike_price", value)} /><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Option side</span><select value={plan.option_side ?? ""} onChange={(event) => updatePlan("option_side", event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}><option value="">Choose</option><option value="CALL">Call</option><option value="PUT">Put</option></select></label></> : null}<Field label="Lot size" value={numberInput(plan.lot_size)} onChange={(value) => updatePlan("lot_size", value)} /><Field label="Setup" type="text" value={plan.setup ?? ""} onChange={(value) => updatePlan("setup", value)} /><label className="block sm:col-span-2 lg:col-span-3"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Trade thesis</span><textarea value={plan.thesis ?? ""} onChange={(event) => updatePlan("thesis", event.target.value)} className="min-h-20 w-full rounded-lg border px-3 py-2 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} placeholder="Why is this trade being taken?" /></label></div><button disabled={saving || !plan.symbol || calculatedQty < 1 || !validDirection || (isOption && (!plan.expiry_date || !plan.strike_price || !plan.option_side))} className="mt-5 min-h-11 rounded-lg px-5 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{saving ? "Saving…" : "Save trade plan"}</button></form><aside className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><h2 className="text-lg font-bold">Plan summary</h2><dl className="mt-4 space-y-3 text-sm"><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Risk per unit</dt><dd className="font-semibold tabular-nums">{money(riskPerShare || null)}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Quantity</dt><dd className="font-semibold tabular-nums">{calculatedQty || "—"}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Capital needed</dt><dd className="font-semibold tabular-nums">{money(calculatedQty * plan.entry_price || null)}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Maximum loss</dt><dd className="font-semibold tabular-nums">{money(calculatedQty * riskPerShare || null)}</dd></div><div className="flex justify-between gap-3"><dt style={{ color: "var(--text-secondary)" }}>Reward : risk</dt><dd className="font-semibold tabular-nums">{rewardRisk ? `${rewardRisk.toFixed(2)}R` : "Add target"}</dd></div></dl><form onSubmit={(event) => void savePosition(event)} className="mt-5 border-t pt-4" style={{ borderColor: "var(--border)" }}><p className="text-sm font-semibold">Move to Portfolio</p><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{activeProfile ? `This will add an actual open position to ${activeProfile.name}.` : "Unlock a Portfolio first; the plan will remain separate."}</p><div className="mt-3"><Field label="Opened on" type="text" value={positionDate} onChange={setPositionDate} hint="DD-MM-YYYY" /></div><button disabled={saving || !activeProfile || !plan.symbol || calculatedQty < 1 || !toIsoDate(positionDate)} className="mt-3 min-h-11 w-full rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Save as open position</button>{!activeProfile ? <Link href="/portfolio-overview" className="mt-2 inline-flex min-h-10 w-full items-center justify-center rounded-lg border px-4 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Open Portfolio Overview</Link> : null}</form></aside></section>;
}

function CalendarDrilldown({ performance }: { performance: PortfolioPerformance }) {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const calendarByDate = new Map(performance.calendar.map((entry) => [entry.date, entry]));
  const { year, month } = performance.calendar_month;
  const days = Array.from({ length: new Date(year, month, 0).getDate() }, (_, index) => index + 1);
  const selected = selectedDate ? calendarByDate.get(selectedDate) : null;
  return <div><p className="text-sm font-semibold">{new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" }).format(new Date(year, month - 1, 1))}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Select a realised P&amp;L day to inspect its exits by category.</p><div className="mt-3 grid grid-cols-7 gap-2">{days.map((day) => { const date = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`; const entry = calendarByDate.get(date); return <button key={date} type="button" disabled={!entry} aria-pressed={selectedDate === date} onClick={() => setSelectedDate(date)} className="min-h-20 rounded-lg border p-2 text-left disabled:cursor-default disabled:opacity-80" style={{ borderColor: selectedDate === date ? "var(--accent-up)" : "var(--border)", backgroundColor: entry ? (entry.net_pnl >= 0 ? "color-mix(in srgb, var(--accent-up) 14%, var(--surface-raised))" : "color-mix(in srgb, var(--down-text) 14%, var(--surface-raised))") : "var(--surface-raised)" }}><p className="text-xs" style={{ color: "var(--text-secondary)" }}>{day}</p>{entry ? <><p className="mt-2 text-xs font-bold tabular-nums" style={{ color: entry.net_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(entry.net_pnl)}</p><p className="text-[10px]">{entry.exit_count} exit{entry.exit_count === 1 ? "" : "s"}</p></> : null}</button>; })}</div>{selected ? <section className="mt-5 rounded-lg border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex flex-wrap items-baseline justify-between gap-3"><h3 className="font-semibold">{fmtDate(selected.date)} · realised exits</h3><p className="font-bold tabular-nums" style={{ color: selected.net_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(selected.net_pnl)}</p></div><div className="mt-3 flex flex-wrap gap-2">{Object.entries(selected.categories).map(([category, pnl]) => <span key={category} className="rounded-full border px-3 py-2 text-xs font-semibold" style={{ borderColor: "var(--border)" }}>{category} · <span style={{ color: pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(pnl)}</span></span>)}</div><div className="mt-4 overflow-x-auto"><table className="w-full min-w-[680px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr><th className="py-2">Symbol</th><th className="py-2">Category</th><th className="py-2">Setup</th><th className="py-2">Qty</th><th className="py-2">Exit</th><th className="py-2">Net P&amp;L</th></tr></thead><tbody>{selected.events.map((event, index) => <tr key={`${event.symbol}-${index}`} className="border-t" style={{ borderColor: "var(--border)" }}><td className="py-2 font-mono font-semibold">{event.symbol}</td><td>{event.category}</td><td>{event.setup}</td><td>{event.quantity}</td><td>{money(event.exit_price)}</td><td style={{ color: event.realised_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(event.realised_pnl)}</td></tr>)}</tbody></table></div></section> : <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>Choose a coloured day to see its stocks, indices, futures or options exits.</p>}</div>;
}

function PerformanceCentre({ performance, busy, journalDate, setJournalDate, journalText, setJournalText, onSaveJournal, journalEntries }: { performance: PortfolioPerformance; busy: boolean; journalDate: string; setJournalDate: (value: string) => void; journalText: string; setJournalText: (value: string) => void; onSaveJournal: () => void; journalEntries: DailyJournalEntry[] }) {
  const [view, setView] = useState<"overview" | "calendar" | "setups" | "ledger">("overview");
  const calendarByDate = new Map(performance.calendar.map((entry) => [entry.date, entry]));
  const { year, month } = performance.calendar_month;
  const days = Array.from({ length: new Date(year, month, 0).getDate() }, (_, index) => index + 1);
  return <section className="rounded-xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><header className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em]" style={{ color: "var(--accent-up-text)" }}>General &amp; Performance</p><h2 className="mt-1 text-2xl font-bold">Performance Centre</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Only realised exits are included. No Excel import or background refresh is needed.</p></div><div className="flex flex-wrap gap-2">{(["overview", "calendar", "setups", "ledger"] as const).map((item) => <button key={item} type="button" onClick={() => setView(item)} className="min-h-10 rounded-lg px-3 text-sm font-semibold capitalize" style={{ backgroundColor: view === item ? "var(--accent-dim)" : "transparent", color: view === item ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{item === "setups" ? "Setup analysis" : item}</button>)}</div></header><div className="mt-5">{view === "overview" ? <div className="space-y-5"><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6"><Metric label="Today" value={money(performance.summary.today_pnl)} tone={performance.summary.today_pnl >= 0 ? "up" : "down"} /><Metric label="This week" value={money(performance.summary.week_pnl)} tone={performance.summary.week_pnl >= 0 ? "up" : "down"} /><Metric label="This month" value={money(performance.summary.month_pnl)} tone={performance.summary.month_pnl >= 0 ? "up" : "down"} /><Metric label="Win rate" value={performance.summary.win_rate === null ? "—" : `${performance.summary.win_rate}%`} /><Metric label="Net P&amp;L" value={money(performance.summary.net_pnl)} tone={performance.summary.net_pnl >= 0 ? "up" : "down"} /><Metric label="Profit factor" value={performance.summary.profit_factor?.toFixed(2) ?? "—"} /></div><div className="grid gap-5 xl:grid-cols-2"><section className="rounded-lg border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><h3 className="font-semibold">Best setup</h3>{performance.setup_analysis[0] ? <p className="mt-3 text-sm"><span className="font-semibold">{performance.setup_analysis[0].setup}</span> · {performance.setup_analysis[0].trades} exits · {performance.setup_analysis[0].win_rate ?? "—"}% win · <span style={{ color: performance.setup_analysis[0].net_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(performance.setup_analysis[0].net_pnl)}</span></p> : <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>Setup analysis will appear after your first realised exit.</p>}</section><form onSubmit={(event) => { event.preventDefault(); onSaveJournal(); }} className="rounded-lg border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><h3 className="font-semibold">Daily review</h3><div className="mt-3 grid gap-3 sm:grid-cols-[180px_1fr_auto]"><Field label="Date" type="text" value={journalDate} onChange={setJournalDate} hint="DD-MM-YYYY" /><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Review note</span><input value={journalText} onChange={(event) => setJournalText(event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} placeholder="Plan adherence or lesson" /></label><button disabled={busy || !journalText.trim()} className="mt-5 min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>Save</button></div></form></div></div> : null}{view === "calendar" ? <CalendarDrilldown performance={performance} /> : null}{view === "setups" ? <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr><th className="py-2">Setup</th><th className="py-2">Trades</th><th className="py-2">Win rate</th><th className="py-2">Average R</th><th className="py-2">Net P&amp;L</th></tr></thead><tbody>{performance.setup_analysis.map((row) => <tr key={row.setup} className="border-t" style={{ borderColor: "var(--border)" }}><td className="py-3 font-semibold">{row.setup}</td><td>{row.trades}</td><td>{row.win_rate ?? "—"}%</td><td>{row.average_r ?? "—"}</td><td style={{ color: row.net_pnl >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(row.net_pnl)}</td></tr>)}{!performance.setup_analysis.length ? <tr><td colSpan={5} className="py-8 text-center" style={{ color: "var(--text-secondary)" }}>No realised setup data yet.</td></tr> : null}</tbody></table></div> : null}{view === "ledger" ? <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr><th className="py-2">Date</th><th className="py-2">Symbol</th><th className="py-2">Setup</th><th className="py-2">Exit reason</th><th className="py-2">Qty</th><th className="py-2">Net P&amp;L</th></tr></thead><tbody>{performance.ledger.filter((row) => row.realised_pnl !== undefined).map((row, index) => <tr key={`${row.symbol}-${row.date}-${index}`} className="border-t" style={{ borderColor: "var(--border)" }}><td className="py-3">{fmtDate(row.date)}</td><td className="font-mono font-semibold">{row.symbol}</td><td>{row.setup || "Unclassified"}</td><td>{row.exit_reason?.replaceAll("_", " ") || "—"}</td><td>{row.quantity}</td><td style={{ color: (row.realised_pnl ?? 0) >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{money(row.realised_pnl)}</td></tr>)}</tbody></table></div> : null}</div>{journalEntries.length ? <p className="mt-4 text-xs" style={{ color: "var(--text-secondary)" }}>Latest review: {fmtDate(journalEntries[0].entry_date)} · {journalEntries[0].notes}</p> : null}</section>;
}

export function PortfolioOverviewDesk() {
  const [profiles, setProfiles] = useState<PortfolioProfile[]>([]);
  const [activeProfile, setActiveProfile] = useState<PortfolioProfile | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [overview, setOverview] = useState<PortfolioOverview | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [prices, setPrices] = useState<Record<string, DisplayPrice>>({});
  const [pricesRefreshing, setPricesRefreshing] = useState(false);
  const [performance, setPerformance] = useState<PortfolioPerformance | null>(null);
  const [journalText, setJournalText] = useState("");
  const [journalDate, setJournalDate] = useState(todayDdMmYyyy());
  const [journalEntries, setJournalEntries] = useState<DailyJournalEntry[]>([]);

  async function refresh(profile: PortfolioProfile, sessionToken: string) {
    const [next, performanceData, journalData] = await Promise.all([getPortfolioOverview(profile.portfolio_id, sessionToken), getPortfolioPerformance(profile.portfolio_id, sessionToken), getPortfolioJournal(profile.portfolio_id, sessionToken)]);
    setOverview(next); setPerformance(performanceData); setJournalEntries(journalData.entries);
  }
  useEffect(() => {
    void getPortfolios().then((result) => {
      setProfiles(result.portfolios);
      try {
        const raw = sessionStorage.getItem("jovado-active-portfolio");
        if (!raw) return;
        const saved = JSON.parse(raw) as PortfolioProfile;
        const sessionToken = sessionStorage.getItem(`jovado-portfolio:${saved.portfolio_id}`);
        if (!sessionToken || !result.portfolios.some((profile) => profile.portfolio_id === saved.portfolio_id)) return;
        setActiveProfile(saved); setToken(sessionToken);
        void refresh(saved, sessionToken).catch(() => { setActiveProfile(null); setToken(null); setOverview(null); });
      } catch { /* Invalid browser state is treated as locked. */ }
    }).catch(() => setNotice("Portfolio service is unavailable. Restart TradON and try again."));
  }, []);
  async function createNew(name: string, password: string, capital: number) {
    try {
      setBusy(true);
      const result = await createPortfolio({ name, password, initial_capital: capital });
      setProfiles((current) => [...current, result.portfolio]);
      setActiveProfile(result.portfolio); setToken(result.session_token);
      sessionStorage.setItem(`jovado-portfolio:${result.portfolio.portfolio_id}`, result.session_token);
      sessionStorage.setItem("jovado-active-portfolio", JSON.stringify(result.portfolio));
      await refresh(result.portfolio, result.session_token);
      setNotice(`${result.portfolio.name} is protected and ready.`);
    } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not create this Portfolio."); }
    finally { setBusy(false); }
  }
  async function unlockExisting(portfolioId: string, password: string) {
    try {
      setBusy(true);
      const result = await unlockPortfolio(portfolioId, password);
      setActiveProfile(result.portfolio); setToken(result.session_token);
      sessionStorage.setItem(`jovado-portfolio:${result.portfolio.portfolio_id}`, result.session_token);
      sessionStorage.setItem("jovado-active-portfolio", JSON.stringify(result.portfolio));
      await refresh(result.portfolio, result.session_token);
      setNotice(`${result.portfolio.name} is unlocked for this session.`);
    } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not unlock this Portfolio."); }
    finally { setBusy(false); }
  }
  function lock() {
    if (activeProfile) sessionStorage.removeItem(`jovado-portfolio:${activeProfile.portfolio_id}`);
    sessionStorage.removeItem("jovado-active-portfolio");
    setActiveProfile(null); setToken(null); setOverview(null); setPerformance(null); setJournalEntries([]); setNotice("Portfolio locked.");
  }
  async function refreshPrices() {
    if (!overview?.positions.length) return;
    try {
      setPricesRefreshing(true);
      const results = await Promise.allSettled(overview.positions.map(async (position) => ({ symbol: position.symbol, quote: await getLiveChartQuote(position.symbol) })));
      const next: Record<string, DisplayPrice> = {};
      for (const result of results) {
        if (result.status !== "fulfilled") continue;
        const { symbol, quote } = result.value;
        if (quote.status === "LIVE" && typeof quote.ltp === "number") next[symbol] = { price: quote.ltp, asOf: quote.retrieved_at ?? null, live: true };
      }
      setPrices((current) => ({ ...current, ...next }));
      setNotice(Object.keys(next).length ? `Updated live prices for ${Object.keys(next).length} position${Object.keys(next).length === 1 ? "" : "s"}.` : "Live prices are unavailable right now. Showing the latest confirmed closes.");
    } catch { setNotice("Live prices are unavailable right now. Showing the latest confirmed closes."); }
    finally { setPricesRefreshing(false); }
  }
  async function partialExit(positionId: string, payload: { exited_on: string; quantity: number; exit_price: number; charges: number; exit_reason: string | null; notes: string | null }) {
    if (!activeProfile || !token) return;
    try {
      setBusy(true);
      const result = await recordPortfolioPartialExit(activeProfile.portfolio_id, positionId, token, payload);
      await refresh(activeProfile, token);
      setNotice(`${result.remaining_quantity} share${result.remaining_quantity === 1 ? "" : "s"} remain open. Realised P&L: ${money(result.realised_pnl)}.`);
    } catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not record this partial booking."); }
    finally { setBusy(false); }
  }
  async function addShares(positionId: string, payload: { added_on: string; quantity: number; entry_price: number; charges: number; notes: string | null }) {
    if (!activeProfile || !token) return;
    try { setBusy(true); const result = await addPortfolioPositionShares(activeProfile.portfolio_id, positionId, token, payload); await refresh(activeProfile, token); setNotice(`${result.quantity} shares added. New average entry: ${money(result.average_entry_price)}.`); }
    catch (cause) { setNotice(cause instanceof ApiError ? cause.message : "Could not add these shares."); }
    finally { setBusy(false); }
  }
  async function saveJournal() {
    if (!activeProfile || !token || !journalText.trim()) return;
    try { setBusy(true); const date = toIsoDate(journalDate); if (!date) throw new Error("Use DD-MM-YYYY for the journal date."); await savePortfolioJournal(activeProfile.portfolio_id, token, { entry_date: date, notes: journalText.trim() }); setJournalText(""); await refresh(activeProfile, token); setNotice("Daily journal saved."); }
    catch (cause) { setNotice(cause instanceof ApiError ? cause.message : cause instanceof Error ? cause.message : "Could not save the journal."); }
    finally { setBusy(false); }
  }
  return <main className="mx-auto max-w-[1900px] space-y-5 px-4 py-6 md:px-6 md:py-8"><header><p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Private capital workspace</p><h1 className="mt-1 font-[family-name:var(--font-heading)] text-3xl font-bold">Portfolio Overview</h1><p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Capital, open positions, risk and indicative P&amp;L are kept separate for each protected Portfolio.</p></header>{notice ? <p role="status" className="rounded-lg border px-4 py-3 text-sm" style={{ borderColor: "var(--accent-up)", backgroundColor: "var(--accent-dim)", color: "var(--text-primary)" }}>{notice}</p> : null}<PortfolioOpenPositions profiles={profiles} activeProfile={activeProfile} overview={overview} busy={busy} prices={prices} pricesRefreshing={pricesRefreshing} onCreate={createNew} onUnlock={unlockExisting} onLock={lock} onRefreshPrices={() => void refreshPrices()} onPartialExit={partialExit} onAddShares={addShares} />{activeProfile && performance ? <PerformanceCentre performance={performance} busy={busy} journalDate={journalDate} setJournalDate={setJournalDate} journalText={journalText} setJournalText={setJournalText} onSaveJournal={() => void saveJournal()} journalEntries={journalEntries} /> : null}</main>;
}

function TrackerView({ data, onOpenChart }: { data: NonNullable<WatchlistDeskData["tracker_import"]>["snapshot"]; onOpenChart: (symbol: string) => void }) {
  const performance = data.performance;
  const risk = data.risk_settings;
  const charges = data.charges;
  return <div className="space-y-5"><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6"><Metric label="Completed trades" value={String(performance.total_trades ?? "—")} /><Metric label="Win rate" value={performance.win_rate === null ? "—" : `${performance.win_rate ?? "—"}%`} /><Metric label="Net P&L" value={money(asNumber(performance.net_pnl))} tone={(asNumber(performance.net_pnl) ?? 0) >= 0 ? "up" : "down"} /><Metric label="Profit factor" value={performance.profit_factor === null ? "—" : String(performance.profit_factor ?? "—")} /><Metric label="Capital" value={money(asNumber(risk.capital))} /><Metric label="Max loss / trade" value={money(asNumber(risk.max_loss_per_trade))} /></div><div className="rounded-xl border p-4 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="font-semibold">Imported tracker rules</p><p className="mt-2" style={{ color: "var(--text-secondary)" }}>Risk per trade: {risk.max_risk_per_trade_pct ?? "—"}% · Daily loss cap: {money(asNumber(risk.max_daily_loss))} · Max positions: {risk.max_open_positions ?? "—"} · Sector cap: {risk.max_sector_concentration_pct ?? "—"}%</p>{data.warnings.map((warning) => <p key={warning} className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>{warning}</p>)}</div><section className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="font-semibold">Charges calculator</h2><div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Metric label="Segment" value={String(charges.segment ?? "—")} /><Metric label="Total charges" value={money(asNumber(charges.total_charges))} /><Metric label="Net P&L after charges" value={money(asNumber(charges.net_pnl))} tone={(asNumber(charges.net_pnl) ?? 0) >= 0 ? "up" : "down"} /><Metric label="Break-even price" value={money(asNumber(charges.break_even_price))} /></div></section><TrackerTable title="Tracker Watchlist" rows={data.watchlist} columns={[{ key: "Symbol", label: "Stock" }, { key: "Company Name", label: "Company" }, { key: "Sector", label: "Sector" }, { key: "CMP (₹)", label: "CMP", money: true }, { key: "Target (₹)", label: "Target", money: true }, { key: "Stop Loss (₹)", label: "Stop", money: true }, { key: "Setup", label: "Setup" }]} onOpenChart={onOpenChart} /><TrackerTable title="Position Tracker" rows={data.positions} columns={[{ key: "Symbol", label: "Stock" }, { key: "Segment", label: "Segment" }, { key: "Trade Type", label: "Type" }, { key: "Entry Date", label: "Entry date", date: true }, { key: "Remaining Qty", label: "Remaining" }, { key: "Avg Cost (₹)", label: "Average", money: true }, { key: "Target (₹)", label: "Target", money: true }, { key: "Stop Loss (₹)", label: "Stop", money: true }, { key: "Status", label: "Status" }]} onOpenChart={onOpenChart} /><TrackerTable title="Partial Exits" rows={data.partial_exits} columns={[{ key: "Exit Date", label: "Exit date", date: true }, { key: "Symbol", label: "Stock" }, { key: "Exit Qty", label: "Qty" }, { key: "Exit Price (₹)", label: "Exit", money: true }, { key: "Net P&L (₹)", label: "Net P&L", money: true }, { key: "Reason / Notes", label: "Notes" }]} onOpenChart={onOpenChart} /><TrackerTable title="Trade Journal" rows={data.trade_journal} columns={[{ key: "Date", label: "Date", date: true }, { key: "Symbol", label: "Stock" }, { key: "Segment", label: "Segment" }, { key: "Direction", label: "Direction" }, { key: "Net P&L (₹)", label: "Net P&L", money: true }, { key: "Setup / Strategy", label: "Setup" }, { key: "Notes & Lessons", label: "Notes" }]} onOpenChart={onOpenChart} /></div>;
}
