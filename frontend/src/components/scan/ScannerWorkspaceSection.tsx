"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { GlassCard } from "@/components/ui/GlassCard";
import {
  ApiError,
  getCombinedRadar,
  getManualWatchlist,
  getPersonalFilterOptions,
  getScannerWorkspaceCatalog,
  getScannerWorkspaceResults,
  getScannerValidation,
  getStrategyHistory,
  getStrategyLists,
  importScannerSnapshot,
  removeManualWatchlistItem,
  runAllLocalScanners,
  runOneScanner,
  searchSymbols,
  saveManualWatchlistItem,
  savePersonalFilter,
  type RadarSymbol,
  type ScannerCatalogItem,
  type ScannerWorkspaceResult,
  type ScannerValidation,
  type StrategyListItem,
  type WatchlistItem,
} from "@/lib/api";

const WORKSPACE_TABS = ["Scanners", "Combined Radar", "Strategy Lists", "Personal Filter", "My Watchlist", "Removed History"] as const;
type WorkspaceTab = (typeof WORKSPACE_TABS)[number];
function todayInIndia(): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date()).replaceAll("/", "-");
}

function toIsoDate(value: string): string | null {
  const match = value.trim().match(/^(\d{2})-(\d{2})-(\d{4})$/);
  if (!match) return null;
  const [, day, month, year] = match;
  const parsed = new Date(`${year}-${month}-${day}T00:00:00Z`);
  return Number.isNaN(parsed.getTime()) || parsed.getUTCDate() !== Number(day) || parsed.getUTCMonth() + 1 !== Number(month) ? null : `${year}-${month}-${day}`;
}

function formatDisplayDate(value: string): string {
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${match[3]}-${match[2]}-${match[1]}` : value;
}

function statusColor(status: string): string {
  if (status === "VALID" || status === "READY" || status === "MATCH" || status === "IMPORTED") return "var(--accent-up)";
  if (status === "WARNING" || status === "WATCH" || status === "RE_ENTRY_WATCH") return "#fbbf24";
  if (status === "INVALIDATED" || status === "NO_MATCH") return "var(--down)";
  return "var(--text-secondary)";
}

function formatPrice(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatVolume(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

function scannerReason(evidence: Record<string, unknown>): string {
  const reason = evidence.reason;
  return typeof reason === "string" ? reason : "Scanner conditions matched.";
}

function SmallStat({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="rounded-xl border px-3 py-2.5" style={{ borderColor: "var(--border)", backgroundColor: "color-mix(in srgb, var(--surface) 74%, transparent)" }}>
      <p className="text-[10px] font-semibold uppercase tracking-[0.1em]" style={{ color: "var(--text-secondary)" }}>{label}</p>
      <p className="mt-0.5 text-lg font-bold" style={{ color: "var(--text-primary)" }}>{value}</p>
      {detail ? <p className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>{detail}</p> : null}
    </div>
  );
}

export function ScannerWorkspaceSection({ initialTab = "Scanners" }: { initialTab?: WorkspaceTab } = {}) {
  const [activeTab, setActiveTab] = useState<WorkspaceTab>(initialTab);
  const [catalog, setCatalog] = useState<ScannerCatalogItem[]>([]);
  const [radar, setRadar] = useState<RadarSymbol[]>([]);
  const [strategies, setStrategies] = useState<StrategyListItem[]>([]);
  const [history, setHistory] = useState<{ symbol: string; strategy_key: string; current_status: string; reason: string; occurred_at: string }[]>([]);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [availableFlags, setAvailableFlags] = useState<{ key: string; label: string; color: string }[]>([]);
  const [filterOptions, setFilterOptions] = useState<Record<string, string[]>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedResult, setSelectedResult] = useState<ScannerWorkspaceResult | null>(null);
  const [validation, setValidation] = useState<ScannerValidation | null>(null);
  const [scannerSearch, setScannerSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [symbolsText, setSymbolsText] = useState("");
  const [asOfDate, setAsOfDate] = useState(todayInIndia());
  const [saving, setSaving] = useState(false);
  const [filterName, setFilterName] = useState("");
  const [filterUniverse, setFilterUniverse] = useState("scanner_universe");
  const [filterConditions, setFilterConditions] = useState<Record<string, string[]>>({});
  const [watchSymbol, setWatchSymbol] = useState("");
  const [watchNotes, setWatchNotes] = useState("");
  const [watchFlags, setWatchFlags] = useState<string[]>([]);
  const [symbolSuggestions, setSymbolSuggestions] = useState<{ symbol: string; name: string }[]>([]);
  const [watchlistFilter, setWatchlistFilter] = useState("all");
  const [watchlistSort, setWatchlistSort] = useState<"az" | "za">("az");
  const [watchlistNotice, setWatchlistNotice] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      // The catalog is the workspace's primary data.  Load it first so that a
      // nonessential tab (watchlist, history, or radar) cannot make the
      // scanner names disappear.
      const catalogData = await getScannerWorkspaceCatalog();
      setCatalog(catalogData.scanners);
      setSelectedId((current) => current ?? catalogData.scanners[0]?.scanner_id ?? null);
      const [radarResult, strategyResult, historyResult, watchResult, filterResult] = await Promise.allSettled([
        getCombinedRadar(), getStrategyLists(), getStrategyHistory(), getManualWatchlist(), getPersonalFilterOptions(),
      ]);
      // Scanner output must remain usable even if an optional workspace tab
      // (radar, history, watchlist or personal filters) is temporarily busy.
      // Previously one auxiliary failure made this entire page look offline.
      if (radarResult.status === "fulfilled") setRadar(radarResult.value.symbols);
      if (strategyResult.status === "fulfilled") setStrategies(strategyResult.value.strategies);
      if (historyResult.status === "fulfilled") setHistory(historyResult.value.events);
      if (watchResult.status === "fulfilled") {
        setWatchlist(watchResult.value.items);
        setAvailableFlags(watchResult.value.available_flags);
      }
      if (filterResult.status === "fulfilled") setFilterOptions(filterResult.value.options);
      setError(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Scanner Workspace could not load.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const kickoff = window.setTimeout(() => { void refresh(); }, 0);
    return () => window.clearTimeout(kickoff);
  }, [refresh]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    void getScannerWorkspaceResults(selectedId)
      .then((data) => { if (active) { setSelectedResult(data); setError(null); } })
      .catch((cause) => { if (active) setError(cause instanceof ApiError ? cause.message : "Scanner output could not load."); });
    // Validation compares a calculated run with an optional saved reference
    // list. It must never block the calculated scanner output itself.
    void getScannerValidation(selectedId)
      .then((validationData) => { if (active) setValidation(validationData); })
      .catch(() => { if (active) setValidation(null); });
    return () => { active = false; };
  }, [selectedId]);

  useEffect(() => {
    const query = watchSymbol.trim();
    if (query.length < 2) {
      const clear = window.setTimeout(() => setSymbolSuggestions([]), 0);
      return () => window.clearTimeout(clear);
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void searchSymbols(query, "stock", controller.signal)
        .then((response) => setSymbolSuggestions(response.results.slice(0, 8).map((item) => ({ symbol: item.symbol, name: item.name }))))
        .catch(() => { if (!controller.signal.aborted) setSymbolSuggestions([]); });
    }, 180);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [watchSymbol]);

  const filteredCatalog = useMemo(() => {
    const query = scannerSearch.trim().toLowerCase();
    const activeScanners = catalog.filter((item) => item.source_type !== "chartink_snapshot");
    return query ? activeScanners.filter((item) => `${item.label} ${item.timeframe}`.toLowerCase().includes(query)) : activeScanners;
  }, [catalog, scannerSearch]);
  useEffect(() => {
    if (selectedId && filteredCatalog.some((item) => item.scanner_id === selectedId)) return;
    setSelectedId(filteredCatalog[0]?.scanner_id ?? null);
  }, [filteredCatalog, selectedId]);
  const selected = catalog.find((item) => item.scanner_id === selectedId) ?? null;
  const nativeCount = catalog.filter((item) => item.source_type === "native_engine").length;
  const formulaCount = catalog.filter((item) => item.source_type === "user_formula").length;
  const calculatedCount = nativeCount + formulaCount;
  const formulaCoverage = catalog.filter((item) => item.source_type === "user_formula").map((item) => item.latest_run?.coverage ?? "UNKNOWN");
  const formulaAvailableCount = formulaCoverage.filter((coverage) => coverage === "READY" || coverage === "PARTIAL").length;
  const formulaPartialCount = formulaCoverage.filter((coverage) => coverage === "PARTIAL").length;
  const formulaBlockedCount = formulaCoverage.filter((coverage) => coverage === "MISSING_SOURCE_DATA").length;
  const formulaUnknownCount = formulaCoverage.filter((coverage) => coverage === "UNKNOWN").length;
  const formulaCoverageDetail = formulaUnknownCount
    ? `${formulaUnknownCount} not evaluated yet`
    : formulaBlockedCount
      ? `${formulaPartialCount} partial · ${formulaBlockedCount} need source data`
      : formulaPartialCount
        ? `${formulaPartialCount} have newer-listing gaps`
        : "all formula data available";
  const visibleWatchlist = useMemo(() => {
    const items = watchlistFilter === "all"
      ? watchlist
      : watchlist.filter((item) => item.flags.some((flag) => flag.key === watchlistFilter));
    return [...items].sort((left, right) => watchlistSort === "az"
      ? left.symbol.localeCompare(right.symbol)
      : right.symbol.localeCompare(left.symbol));
  }, [watchlist, watchlistFilter, watchlistSort]);
  const formulaDataRequired = typeof selectedResult?.run?.metadata?.result_counts === "object" && selectedResult.run.metadata.result_counts !== null
    ? Number((selectedResult.run.metadata.result_counts as Record<string, unknown>).DATA_REQUIRED ?? 0)
    : 0;

  const chooseScanner = (scannerId: string) => {
    setSelectedId(scannerId);
    setSymbolsText("");
  };

  const importSnapshot = async () => {
    if (!selected) return;
    const symbols = symbolsText.split(/[\s,]+/).map((value) => value.trim()).filter(Boolean);
    if (!symbols.length) {
      setError("Paste at least one NSE symbol before saving a snapshot.");
      return;
    }
    const parsedDate = toIsoDate(asOfDate);
    if (!parsedDate) {
      setError("Use DD-MM-YYYY for the reference date.");
      return;
    }
    setSaving(true);
    try {
      await importScannerSnapshot(selected.scanner_id, parsedDate, symbols);
      setSymbolsText("");
      await refresh();
      setSelectedResult(await getScannerWorkspaceResults(selected.scanner_id));
      setError(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Snapshot could not be saved.");
    } finally {
      setSaving(false);
    }
  };

  const runSelectedScanner = async () => {
    if (!selected || selected.source_type === "chartink_snapshot") return;
    setSaving(true);
    try {
      await runOneScanner(selected.scanner_id);
      await refresh();
      const [nextResult, nextValidation] = await Promise.all([getScannerWorkspaceResults(selected.scanner_id), getScannerValidation(selected.scanner_id)]);
      setSelectedResult(nextResult); setValidation(nextValidation); setError(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "This scanner could not run.");
    } finally {
      setSaving(false);
    }
  };

  const runLocalScanners = async () => {
    setSaving(true);
    try {
      const result = await runAllLocalScanners();
      await refresh();
      if (selected) setSelectedResult(await getScannerWorkspaceResults(selected.scanner_id));
      setError(result.status === "COMPLETE" ? null : "Some local scanners could not complete. Open the relevant scanner to review its status.");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Local scanners could not run.");
    } finally {
      setSaving(false);
    }
  };

  const toggleCondition = (group: string, value: string) => {
    setFilterConditions((current) => {
      const values = current[group] ?? [];
      const next = values.includes(value) ? values.filter((item) => item !== value) : [...values, value];
      return next.length ? { ...current, [group]: next } : Object.fromEntries(Object.entries(current).filter(([key]) => key !== group));
    });
  };

  const saveFilter = async () => {
    if (!filterName.trim()) {
      setError("Give this personal filter a name before saving it.");
      return;
    }
    setSaving(true);
    try {
      await savePersonalFilter(filterName, filterUniverse, filterConditions);
      setFilterName("");
      setError(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Personal filter could not be saved.");
    } finally {
      setSaving(false);
    }
  };

  const saveWatchlist = async () => {
    if (!watchSymbol.trim()) {
      setError("Enter a stock symbol to add it to My Watchlist.");
      return;
    }
    setSaving(true);
    try {
      const savedSymbol = watchSymbol.trim().toUpperCase();
      await saveManualWatchlistItem(savedSymbol, watchNotes || null, watchFlags);
      setWatchSymbol(""); setWatchNotes(""); setWatchFlags([]);
      await refresh();
      setWatchlistNotice(`${savedSymbol} was added to My Watchlist.`);
      setError(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Watchlist item could not be saved.");
    } finally {
      setSaving(false);
    }
  };

  const removeWatchlist = async (symbol: string) => {
    try {
      await removeManualWatchlistItem(symbol);
      await refresh();
      setWatchlistNotice(`${symbol} was removed from My Watchlist.`);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Watchlist item could not be removed.");
    }
  };

  return (
    <div className="mt-4 space-y-4">
      <GlassCard className="!p-4">
        <div className="flex flex-col justify-between gap-4 xl:flex-row xl:items-center">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.15em]" style={{ color: "var(--accent-up)" }}>Scanner workspace</p>
            <h2 className="mt-1 text-xl font-bold" style={{ color: "var(--text-primary)" }}>Run every active scanner, then review one radar</h2>
            <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Each active scanner runs separately inside TradON. Exact duplicate rules and old reference-only links are kept out of this working list, so this page stays focused on your actual scanner output.</p>
          </div>
          <div className="grid grid-cols-3 gap-2 sm:min-w-[420px]">
            <SmallStat label="Active scanners" value={String(calculatedCount)} detail={`${nativeCount} engines · ${formulaCount} distinct formulas`} />
            <SmallStat label="TradON engines" value={String(nativeCount)} detail="run inside TradON" />
            <SmallStat label="Formula coverage" value={`${formulaAvailableCount}/${formulaCount}`} detail={formulaCoverageDetail} />
          </div>
        </div>
      </GlassCard>

      <div className="flex gap-1 overflow-x-auto border-b pb-px" style={{ borderColor: "var(--border)" }}>
        {WORKSPACE_TABS.map((tab) => {
          const active = activeTab === tab;
          return <button key={tab} type="button" onClick={() => setActiveTab(tab)} className="whitespace-nowrap border-b-2 px-3 py-2 text-sm font-semibold" style={{ borderColor: active ? "var(--accent-up)" : "transparent", color: active ? "var(--text-primary)" : "var(--text-secondary)" }}>{tab}</button>;
        })}
      </div>

      {error ? <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm" style={{ borderColor: "var(--down)", backgroundColor: "color-mix(in srgb, var(--down) 11%, transparent)", color: "var(--down-text)" }}><p>{error}</p><button type="button" onClick={() => void refresh()} className="rounded-lg border px-3 py-1.5 text-xs font-bold" style={{ borderColor: "var(--down)", color: "var(--down-text)" }}>Try again</button></div> : null}
      {loading ? <div role="status" aria-live="polite" className="h-72 animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} /> : null}

      {!loading && activeTab === "Scanners" ? (
        <div className="grid gap-4 xl:grid-cols-[320px_minmax(0,1fr)]">
          <GlassCard className="!p-3">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><div><p className="text-sm font-bold">{calculatedCount} active scanners</p><p className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>Run any one scanner or run all active scanners together. A scanner that needs unavailable source data is clearly marked instead of producing a false result.</p></div><div className="flex items-center gap-2"><input aria-label="Find scanner" value={scannerSearch} onChange={(event) => setScannerSearch(event.target.value)} placeholder="Find scanner" className="w-28 rounded-lg border bg-transparent px-2 py-1 text-xs outline-none" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }} /><button type="button" disabled={saving} onClick={() => void runLocalScanners()} className="rounded-lg px-2.5 py-1.5 text-[11px] font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)", opacity: saving ? 0.6 : 1 }}>{saving ? "Running…" : "Run all scanners"}</button></div></div>
            <div className="max-h-[620px] space-y-1 overflow-y-auto pr-1">
              {filteredCatalog.map((item) => {
                const active = item.scanner_id === selectedId;
                const coverage = item.latest_run?.coverage;
                const runSummary = !item.latest_run
                  ? item.source_type === "native_engine" ? "Awaiting local run" : item.source_type === "chartink_snapshot" ? "Awaiting source snapshot" : "Awaiting formula run"
                  : coverage === "MISSING_SOURCE_DATA" ? `Needs data · ${formatDisplayDate(item.latest_run.as_of_date)}`
                  : coverage === "PARTIAL" ? `${item.latest_run.source_count} matches · partial data`
                  : `${item.latest_run.source_count} matches · ${formatDisplayDate(item.latest_run.as_of_date)}`;
                return <button key={item.scanner_id} type="button" onClick={() => chooseScanner(item.scanner_id)} className="w-full rounded-lg border px-3 py-2 text-left" style={{ borderColor: active ? "var(--accent-up)" : "transparent", backgroundColor: active ? "var(--accent-dim)" : "transparent" }}>
                  <div className="flex items-center justify-between gap-2"><span className="truncate text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{item.label}</span><span className="rounded px-1.5 py-0.5 text-[10px] font-bold" style={{ color: item.source_type === "native_engine" ? "var(--accent-up)" : item.source_type === "chartink_snapshot" ? "#60a5fa" : "#c4b5fd", backgroundColor: "color-mix(in srgb, var(--surface) 80%, transparent)" }}>{item.timeframe}</span></div>
                  <p className="mt-0.5 text-[11px]" style={{ color: coverage === "MISSING_SOURCE_DATA" ? "#fbbf24" : item.latest_run ? "var(--accent-up)" : "var(--text-secondary)" }}>{runSummary}</p>
                </button>;
              })}
            </div>
          </GlassCard>
          <GlassCard>
            {selected ? <>
              <div className="flex flex-col gap-3 border-b pb-4 md:flex-row md:items-start md:justify-between" style={{ borderColor: "var(--border)" }}>
                <div><div className="flex flex-wrap items-center gap-2"><h3 className="text-lg font-bold">{selected.label}</h3><span className="rounded-full border px-2 py-0.5 text-[11px] font-bold" style={{ borderColor: "var(--border)", color: selected.source_type === "native_engine" ? "var(--accent-up)" : selected.source_type === "chartink_snapshot" ? "#60a5fa" : "#c4b5fd" }}>{selected.source_type === "native_engine" ? "TradON ENGINE" : selected.source_type === "chartink_snapshot" ? "REFERENCE LIST" : "TradON FORMULA"}</span>{selected.duplicate_of ? <span className="text-xs" style={{ color: "var(--text-secondary)" }}>Duplicate source record retained</span> : null}</div><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{selected.purpose}</p>{selected.requires.length ? <p className="mt-2 text-xs font-semibold" style={{ color: "#fbbf24" }}>Data required: {selected.requires.join(", ")}</p> : null}{selected.source_url ? <a href={selected.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-block text-xs font-semibold" style={{ color: "var(--accent-up)" }}>Open original scanner ↗</a> : null}</div>
                {selectedResult?.run ? <div className="rounded-xl border px-3 py-2 text-right text-xs" style={{ borderColor: "var(--border)" }}><p style={{ color: "var(--text-secondary)" }}>Latest immutable record</p><p className="mt-0.5 font-bold" style={{ color: "var(--text-primary)" }}>{formatDisplayDate(selectedResult.run.as_of_date)} · {selectedResult.run.source_count} symbols</p></div> : null}
              </div>
              {selected.source_type === "chartink_snapshot" ? <div className="mt-4 rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "color-mix(in srgb, var(--surface) 68%, transparent)" }}>
                <p className="text-sm font-bold">Save a reference list</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Paste the symbols from Chartink only when you want a parity check. This reference never replaces calculated output and never enters Combined Radar.</p>
                <div className="mt-3 grid gap-3 lg:grid-cols-[150px_minmax(0,1fr)_auto]"><input aria-label="Reference date in DD-MM-YYYY" inputMode="numeric" value={asOfDate} onChange={(event) => setAsOfDate(event.target.value)} placeholder="DD-MM-YYYY" className="rounded-lg border bg-transparent px-2 py-2 text-sm" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}/><textarea value={symbolsText} onChange={(event) => setSymbolsText(event.target.value)} placeholder="RELIANCE, HDFCBANK, TCS …" rows={2} className="rounded-lg border bg-transparent px-3 py-2 text-sm outline-none" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}/><button type="button" disabled={saving} onClick={() => void importSnapshot()} className="rounded-lg px-4 py-2 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)", opacity: saving ? 0.6 : 1 }}>{saving ? "Saving…" : "Save reference"}</button></div>
              </div> : <div className="mt-4 flex flex-col gap-3 rounded-xl border px-3 py-3 text-sm md:flex-row md:items-center md:justify-between" style={{ borderColor: formulaDataRequired ? "#fbbf24" : "var(--border)", color: "var(--text-secondary)" }}><div><p>{selected.source_type === "native_engine" ? "This TradON engine evaluates completed market data already stored in TradON." : "This exact formula is evaluated from TradON’s completed candles. Provider-only requirements are marked DATA REQUIRED; nothing is guessed."}</p>{formulaDataRequired ? <p className="mt-1 text-xs font-bold" style={{ color: "#fbbf24" }}>DATA REQUIRED · {formulaDataRequired} symbols await the required provider inputs.</p> : null}</div><button type="button" disabled={saving} onClick={() => void runSelectedScanner()} className="shrink-0 rounded-lg px-3 py-2 text-xs font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)", opacity: saving ? 0.6 : 1 }}>{saving ? "Running…" : "Run this scanner"}</button></div>}
              {validation?.available && validation.ready ? (() => {
                const matched = validation.matched ?? [];
                const missing = validation.missing ?? [];
                const extra = validation.extra ?? [];
                return <div className="mt-4 rounded-xl border p-3" style={{ borderColor: validation.ready ? "var(--border)" : "#fbbf24", backgroundColor: "color-mix(in srgb, var(--surface) 68%, transparent)" }}><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm font-bold">Reference validation</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{validation.ready ? "Calculated output is compared with the saved reference list for the same scanner." : validation.message ?? "Run this scanner and save its matching reference list to compare results."}</p></div>{validation.ready ? <div className="flex flex-wrap gap-2 text-xs"><span style={{ color: "var(--accent-up)" }}>Matched {matched.length}</span><span style={{ color: "#fbbf24" }}>Missing {missing.length}</span><span style={{ color: "var(--down-text)" }}>Extra {extra.length}</span></div> : null}</div>{validation.ready && (missing.length || extra.length) ? <div className="mt-3 grid gap-2 text-xs md:grid-cols-2"><p style={{ color: "var(--text-secondary)" }}>Missing from TradON: {missing.slice(0, 12).join(", ") || "—"}{missing.length > 12 ? " …" : ""}</p><p style={{ color: "var(--text-secondary)" }}>Only in TradON: {extra.slice(0, 12).join(", ") || "—"}{extra.length > 12 ? " …" : ""}</p></div> : null}</div>;
              })() : null}
              <div className="mt-4">
                <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                  <div><p className="text-sm font-bold">Saved output</p><p className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>The scanner match stays unchanged. Market columns are a read-only snapshot for the same completed day.</p></div>
                  <p className="text-xs" style={{ color: "var(--text-secondary)" }}>{selectedResult?.memberships.length ?? 0} symbols</p>
                </div>
                {selectedResult?.memberships.length ? <div className="max-h-[560px] overflow-auto rounded-xl border" style={{ borderColor: "var(--border)" }}><table className="min-w-[1050px] w-full text-sm"><thead><tr className="text-left text-[11px] uppercase" style={{ color: "var(--text-secondary)" }}><th className="px-3 py-2">Symbol</th><th className="px-3 py-2">Result</th><th className="px-3 py-2">Prev close</th><th className="px-3 py-2">Open</th><th className="px-3 py-2">High</th><th className="px-3 py-2">Low</th><th className="px-3 py-2">Close</th><th className="px-3 py-2">Change</th><th className="px-3 py-2">Volume</th><th className="px-3 py-2">Scanner trigger</th><th className="px-3 py-2">Action</th></tr></thead><tbody>{selectedResult.memberships.map((row) => {
                  const quote = row.quote;
                  const changeColor = quote?.change_pct === null || quote?.change_pct === undefined ? "var(--text-secondary)" : quote.change_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)";
                  return <tr key={row.symbol} className="border-t align-top" style={{ borderColor: "var(--border)" }}>
                    <td className="px-3 py-3 font-semibold"><Link href={`/trend-analyzer?symbol=${encodeURIComponent(row.symbol)}`} className="hover:underline" style={{ color: "var(--accent-up-text)" }}>{row.symbol}</Link></td>
                    <td className="px-3 py-3 font-bold" style={{ color: statusColor(row.status) }}>{row.status}</td>
                    <td className="px-3 py-3 tabular-nums">{formatPrice(quote?.previous_close)}</td>
                    <td className="px-3 py-3 tabular-nums">{formatPrice(quote?.open)}</td>
                    <td className="px-3 py-3 tabular-nums">{formatPrice(quote?.high)}</td>
                    <td className="px-3 py-3 tabular-nums">{formatPrice(quote?.low)}</td>
                    <td className="px-3 py-3 tabular-nums font-semibold">{formatPrice(quote?.close)}</td>
                    <td className="px-3 py-3 tabular-nums font-semibold" style={{ color: changeColor }}>{quote?.change_pct === null || quote?.change_pct === undefined ? "—" : `${quote.change_pct >= 0 ? "+" : ""}${quote.change_pct.toFixed(2)}%`}</td>
                    <td className="px-3 py-3 tabular-nums">{formatVolume(quote?.volume)}</td>
                    <td className="max-w-[280px] px-3 py-3"><p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{scannerReason(row.evidence)}</p><details className="mt-1"><summary className="cursor-pointer text-[11px] font-semibold" style={{ color: "var(--accent-up-text)" }}>Rule evidence</summary><p className="mt-1 break-words text-[11px] leading-5" style={{ color: "var(--text-secondary)" }}>{Object.entries(row.evidence).filter(([key]) => key !== "reason").map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`).join(" · ") || "No extra evidence."}</p></details></td>
                    <td className="px-3 py-3"><Link href={`/trend-analyzer?symbol=${encodeURIComponent(row.symbol)}`} className="inline-flex min-h-9 items-center whitespace-nowrap rounded-lg border px-2.5 text-xs font-bold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Open setup</Link></td>
                  </tr>;
                })}</tbody></table></div> : <div className="rounded-xl border border-dashed px-4 py-7 text-center text-sm" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>{selectedResult?.message ?? "Select a scanner to see its saved output."}</div>}</div>
            </> : null}
          </GlassCard>
        </div>
      ) : null}

      {!loading && activeTab === "Combined Radar" ? <GlassCard><div className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-bold uppercase tracking-[0.13em]" style={{ color: "var(--accent-up)" }}>Deduplicated view</p><h3 className="mt-1 text-lg font-bold">Combined Radar</h3><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>A stock appears once with every calculated TradON scanner that found it. Reference lists are excluded; no blended score changes the underlying result.</p></div><SmallStat label="Unique stocks" value={String(radar.length)} detail="latest calculated output" /></div><div className="mt-4 overflow-auto rounded-xl border" style={{ borderColor: "var(--border)" }}><table className="w-full text-sm"><thead><tr className="text-left text-[11px] uppercase" style={{ color: "var(--text-secondary)" }}><th className="px-3 py-2">Symbol</th><th className="px-3 py-2">Matched scanner count</th><th className="px-3 py-2">Scanner IDs</th><th className="px-3 py-2">Action</th></tr></thead><tbody>{radar.map((item) => <tr key={item.symbol} className="border-t" style={{ borderColor: "var(--border)" }}><td className="px-3 py-2 font-bold">{item.symbol}</td><td className="px-3 py-2">{item.source_count}</td><td className="px-3 py-2 text-xs" style={{ color: "var(--text-secondary)" }}>{item.source_scanners.join(", ")}</td><td className="px-3 py-2"><button type="button" onClick={() => { setWatchSymbol(item.symbol); setActiveTab("My Watchlist"); }} className="text-xs font-bold" style={{ color: "var(--accent-up)" }}>+ My Watchlist</button></td></tr>)}{!radar.length ? <tr><td colSpan={4} className="px-3 py-10 text-center" style={{ color: "var(--text-secondary)" }}>Run a calculated scanner first; the Radar will build itself from those results.</td></tr> : null}</tbody></table></div></GlassCard> : null}

      {!loading && activeTab === "Strategy Lists" ? <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">{strategies.map((strategy) => <GlassCard key={strategy.key} className="!p-4"><div className="flex items-start justify-between gap-3"><div><h3 className="font-bold">{strategy.label}</h3><p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{strategy.description}</p></div><span className="rounded-full border px-2 py-0.5 text-xs font-bold" style={{ borderColor: "var(--border)", color: "var(--accent-up)" }}>{strategy.memberships.length}</span></div><div className="mt-3 border-t pt-3" style={{ borderColor: "var(--border)" }}><p className="text-[10px] font-semibold uppercase" style={{ color: "var(--text-secondary)" }}>Invalidation is confirmed by</p><p className="mt-1 text-sm font-bold" style={{ color: "var(--text-primary)" }}>{strategy.invalidation_timeframe}</p></div>{strategy.memberships.length ? <div className="mt-3 space-y-2">{strategy.memberships.map((item) => <div key={item.membership_id} className="flex items-center justify-between rounded-lg border px-2.5 py-2" style={{ borderColor: "var(--border)" }}><span className="font-semibold">{item.symbol}</span><span className="text-xs font-bold" style={{ color: statusColor(item.status) }}>{item.status}</span></div>)}</div> : <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>No current members. The strategy engine adds valid structures; it never removes a past record.</p>}</GlassCard>)}</div> : null}

      {!loading && activeTab === "Personal Filter" ? <GlassCard><p className="text-xs font-bold uppercase tracking-[0.13em]" style={{ color: "var(--accent-up)" }}>Manual only</p><h3 className="mt-1 text-lg font-bold">Build your own filter</h3><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Nothing is selected by default. Your selections only query a universe; they do not alter scanners or automatic strategy lists.</p><div className="mt-4 grid gap-3 md:grid-cols-[minmax(0,1fr)_220px]"><input value={filterName} onChange={(event) => setFilterName(event.target.value)} placeholder="Name this filter" className="rounded-xl border bg-transparent px-3 py-2.5 text-sm outline-none" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}/><select value={filterUniverse} onChange={(event) => setFilterUniverse(event.target.value)} className="rounded-xl border bg-transparent px-3 py-2.5 text-sm" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}><option value="scanner_universe">Scanner universe</option><option value="all_tracked_stocks">All tracked stocks</option></select></div><div className="mt-5 space-y-4">{Object.entries(filterOptions).filter(([key]) => key !== "universe" && key !== "timeframes").map(([group, values]) => <div key={group}><p className="mb-2 text-xs font-bold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>{group.replaceAll("_", " ")}</p><div className="flex flex-wrap gap-2">{values.map((value) => { const active = (filterConditions[group] ?? []).includes(value); return <button key={value} type="button" onClick={() => toggleCondition(group, value)} className="rounded-full border px-3 py-1.5 text-xs font-semibold" style={{ borderColor: active ? "var(--accent-up)" : "var(--border)", backgroundColor: active ? "var(--accent-dim)" : "transparent", color: active ? "var(--text-primary)" : "var(--text-secondary)" }}>{value.replaceAll("_", " ")}</button>; })}</div></div>)}</div><div className="mt-5 flex items-center justify-between border-t pt-4" style={{ borderColor: "var(--border)" }}><p className="text-sm" style={{ color: "var(--text-secondary)" }}>{Object.values(filterConditions).flat().length ? `${Object.values(filterConditions).flat().length} manual conditions selected` : "No conditions selected · all symbols in the chosen universe"}</p><button type="button" onClick={() => void saveFilter()} disabled={saving} className="rounded-lg px-4 py-2 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)", opacity: saving ? 0.6 : 1 }}>Save personal filter</button></div></GlassCard> : null}

      {!loading && activeTab === "My Watchlist" ? (
        <div className="grid gap-4 xl:grid-cols-[430px_minmax(0,1fr)]">
          <GlassCard>
            <p className="text-xs font-bold uppercase tracking-[0.13em]" style={{ color: "var(--accent-up)" }}>Manual pins</p>
            <h3 className="mt-1 text-lg font-bold">My Watchlist</h3>
            <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Start typing a symbol or company name and choose the related NSE stock. You can also add any stock from Scanner Radar directly.</p>
            <div className="relative mt-4">
              <input value={watchSymbol} onChange={(event) => setWatchSymbol(event.target.value.toUpperCase())} placeholder="Search symbol or company, e.g. RELIANCE" className="w-full rounded-xl border bg-transparent px-3 py-2.5 text-sm outline-none" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }} />
              {symbolSuggestions.length ? <div className="absolute z-20 mt-1 w-full overflow-hidden rounded-xl border shadow-xl" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>{symbolSuggestions.map((item) => <button type="button" key={item.symbol} onClick={() => { setWatchSymbol(item.symbol); setSymbolSuggestions([]); }} className="flex w-full items-center justify-between px-3 py-2.5 text-left text-sm hover:opacity-80"><span className="font-bold" style={{ color: "var(--text-primary)" }}>{item.symbol}</span><span className="ml-3 truncate text-xs" style={{ color: "var(--text-secondary)" }}>{item.name}</span></button>)}</div> : null}
            </div>
            <textarea value={watchNotes} onChange={(event) => setWatchNotes(event.target.value)} placeholder="Optional notes" rows={3} className="mt-3 w-full rounded-xl border bg-transparent px-3 py-2.5 text-sm outline-none" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }} />
            <div className="mt-3 flex flex-wrap gap-2">{availableFlags.map((flag) => { const active = watchFlags.includes(flag.key); return <button type="button" key={flag.key} onClick={() => setWatchFlags((current) => active ? current.filter((key) => key !== flag.key) : [...current, flag.key])} className="rounded-full border px-2.5 py-1 text-xs font-semibold" style={{ borderColor: active ? flag.color : "var(--border)", color: active ? flag.color : "var(--text-secondary)" }}>{flag.label}</button>; })}</div>
            <button type="button" onClick={() => void saveWatchlist()} disabled={saving} className="mt-4 rounded-lg px-4 py-2 text-sm font-bold" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)", opacity: saving ? 0.6 : 1 }}>Add to My Watchlist</button>
            {watchlistNotice ? <p role="status" className="mt-2 text-sm" style={{ color: "var(--accent-up)" }}>{watchlistNotice}</p> : null}
          </GlassCard>
          <GlassCard>
            <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-bold">Saved symbols</h3><p className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>{visibleWatchlist.length} shown · {watchlist.length} total</p></div><label className="text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Order <select aria-label="Watchlist order" value={watchlistSort} onChange={(event) => setWatchlistSort(event.target.value as "az" | "za")} className="ml-1 rounded-lg border bg-transparent px-2 py-1.5 text-xs" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}><option value="az">A–Z</option><option value="za">Z–A</option></select></label></div>
            <div className="mt-3 flex flex-wrap gap-2"><button type="button" onClick={() => setWatchlistFilter("all")} className="rounded-full border px-2.5 py-1 text-xs font-semibold" style={{ borderColor: watchlistFilter === "all" ? "var(--accent-up)" : "var(--border)", backgroundColor: watchlistFilter === "all" ? "var(--accent-dim)" : "transparent", color: watchlistFilter === "all" ? "var(--text-primary)" : "var(--text-secondary)" }}>All</button>{availableFlags.map((flag) => <button type="button" key={flag.key} onClick={() => setWatchlistFilter(flag.key)} className="rounded-full border px-2.5 py-1 text-xs font-semibold" style={{ borderColor: watchlistFilter === flag.key ? flag.color : "var(--border)", backgroundColor: watchlistFilter === flag.key ? "color-mix(in srgb, " + flag.color + " 14%, transparent)" : "transparent", color: watchlistFilter === flag.key ? flag.color : "var(--text-secondary)" }}>{flag.label}</button>)}</div>
            <div className="mt-3 space-y-2">{visibleWatchlist.map((item) => <div key={item.symbol} className="rounded-xl border px-3 py-3" style={{ borderColor: "var(--border)" }}><div className="flex items-center justify-between gap-3"><strong>{item.symbol}</strong><button type="button" onClick={() => void removeWatchlist(item.symbol)} className="text-xs font-bold" style={{ color: "var(--down-text)" }}>Remove</button></div>{item.notes ? <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{item.notes}</p> : null}<div className="mt-2 flex flex-wrap gap-1.5">{item.flags.map((flag) => <span key={flag.key} className="rounded-full border px-2 py-0.5 text-[11px] font-semibold" style={{ borderColor: flag.color, color: flag.color }}>{flag.label}</span>)}</div></div>)}{!watchlist.length ? <p className="py-12 text-center text-sm" style={{ color: "var(--text-secondary)" }}>No manual symbols yet.</p> : null}{watchlist.length && !visibleWatchlist.length ? <p className="py-12 text-center text-sm" style={{ color: "var(--text-secondary)" }}>No saved symbols in this category.</p> : null}</div>
          </GlassCard>
        </div>
      ) : null}

      {!loading && activeTab === "Removed History" ? <GlassCard><p className="text-xs font-bold uppercase tracking-[0.13em]" style={{ color: "#fbbf24" }}>Never deleted</p><h3 className="mt-1 text-lg font-bold">Invalidated & re-entry history</h3><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>When a strategy structure breaks on its required closing candle, the symbol is retained here. It can later return through Re-entry Watch.</p><div className="mt-4 overflow-auto rounded-xl border" style={{ borderColor: "var(--border)" }}><table className="w-full text-sm"><thead><tr className="text-left text-[11px] uppercase" style={{ color: "var(--text-secondary)" }}><th className="px-3 py-2">Symbol</th><th className="px-3 py-2">List</th><th className="px-3 py-2">State</th><th className="px-3 py-2">Reason</th></tr></thead><tbody>{history.map((item, index) => <tr key={`${item.symbol}-${index}`} className="border-t" style={{ borderColor: "var(--border)" }}><td className="px-3 py-2 font-semibold">{item.symbol}</td><td className="px-3 py-2">{item.strategy_key.replaceAll("_", " ")}</td><td className="px-3 py-2 font-bold" style={{ color: statusColor(item.current_status) }}>{item.current_status}</td><td className="px-3 py-2 text-xs" style={{ color: "var(--text-secondary)" }}>{item.reason}</td></tr>)}{!history.length ? <tr><td colSpan={4} className="px-3 py-10 text-center" style={{ color: "var(--text-secondary)" }}>No invalidations have been recorded yet.</td></tr> : null}</tbody></table></div></GlassCard> : null}
    </div>
  );
}
