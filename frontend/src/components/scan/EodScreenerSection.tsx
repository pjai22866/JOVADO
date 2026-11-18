"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { apiFetch, type IndexValue } from "@/lib/api";
import { groupUniverseIndices } from "@/lib/screener-library";
import { StockeZeeComparison } from "./StockeZeeComparison";
import styles from "./screener-library.module.css";

type Card = {
  id: string; title: string; group: string; description: string; period?: number;
  value_label?: string; reference_label?: string | null; bias?: "bullish" | "bearish" | "neutral";
};
type SignalCandle = {
  date: string; open: number | null; high: number | null; low: number | null;
  close: number | null; volume: number | null;
};
type Row = {
  symbol: string; name: string | null; status: "MATCH" | "NO_MATCH" | "DATA_REQUIRED";
  jovado_status?: "MATCH" | "NO_MATCH" | "DATA_REQUIRED";
  stockezee_match?: boolean;
  stockezee_percentage_match?: boolean;
  stockezee_quantity_match?: boolean;
  outside_jovado_universe?: boolean;
  reason: string | null; close: number | null; change_pct?: number | null;
  delivery_pct?: number | null; delivery_quantity?: number | null; volume?: number | null;
  open?: number | null; high?: number | null; low?: number | null; reference_level?: number | null;
  avg_delivery_5?: number | null; avg_delivery_20?: number | null;
  weighted_delivery_20?: number | null;
  weighted_delivery_5?: number | null;
  weighted_delivery_15?: number | null;
  regular_delivery_observations?: number;
  official_prior_delivery_observations?: number;
  session_delivery_quantity_source?: "NSE" | "ESTIMATED" | null;
  regular_quantity_ratio?: number | null;
  regular_volume_ratio?: number | null;
  delivery_pct_ratio?: number | null;
  quantity_ratio?: number | null; volume_ratio?: number | null;
  recent_delivery?: (number | null)[];
  signal_candles?: SignalCandle[];
  vwap?: number | null; previous_vwap?: number | null; previous_close?: number | null;
  cmf?: number | null; previous_cmf?: number | null;
  rsi?: number | null; previous_rsi?: number | null;
  trend_value?: number | null; previous_trend_value?: number | null; trend_reference?: number | null;
  trend_pivots?: { date: string; price: number; value: number }[];
  range_high?: number | null; range_low?: number | null; direction?: string | null;
  opening_range_source?: string | null;
  relative_volume?: number | null; relative_volume_sessions?: number | null; volume_as_of?: string | null;
  pivots?: { date: string; price: number; cmf: number }[];
};
type Result = {
  rows: Row[]; as_of_date: string | null; expected_date: string | null;
  as_of_time?: string | null; as_of_duration_minutes?: number | null;
  reference_from?: string | null; reference_to?: string | null;
  notice?: string | null;
  coverage: { total: number; evaluated: number; needs_data: number; matches: number };
  local_coverage?: Result["coverage"];
};
type Timeframe = "1D" | "1H";
type OpeningMinutes = "5" | "15" | "30";
type Settings = { condition: string; index: string; timeframe?: Timeframe; openingMinutes?: OpeningMinutes; volumeShocker?: boolean; eqOnly?: boolean };
type Family = "trend" | "delivery" | "ohlc" | "volume" | "oscillators" | "price-action" | "candlestick" | "vwap";
const gapConditions = new Set(["gap_up", "gap_down"]);
const openingRange = "opening_range";
const previousDayHighBreakout = "previous_day_high_breakout";
const previousDayLowBreakout = "previous_day_low_breakout";
const stockezeePreviousDayHigh = "stockezee_previous_day_high";
const volumeShocker = "volume_shocker";
const deliveryActivity = "delivery_activity";
const deliveryAbove20d = "stockezee_delivery_above_20d";
const deliveryQuantitySpike = "stockezee_quantity_spike";
const legacyDeliveryCards = new Map([
  ["above_20d", deliveryAbove20d],
  ["quantity_spike", deliveryQuantitySpike],
]);
const quantityThreshold = 1.5;
const reversal = "bullish_reversal";
const earlyReversal = "bullish_reversal_early";
const integer = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const cmfValue = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 4, maximumFractionDigits: 6 });
const format = (value: number | null | undefined, suffix = "") => value == null ? "—" : decimal.format(value) + suffix;
const isSame = (a: Settings, b: Settings) => a.condition === b.condition && a.index === b.index && Boolean(a.eqOnly) === Boolean(b.eqOnly) &&
  (a.timeframe ?? "1D") === (b.timeframe ?? "1D") &&
  (a.condition !== openingRange || ((a.openingMinutes ?? "15") === (b.openingMinutes ?? "15") &&
    Boolean(a.volumeShocker) === Boolean(b.volumeShocker)));
const hourlyClock = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
});
const deliveryColumns = [
  ["close", "Close ₹", (row: Row) => format(row.close)],
  ["change_pct", "Change %", (row: Row) => format(row.change_pct, "%")],
  ["delivery_pct", "Delivery %", (row: Row) => format(row.delivery_pct, "%")],
  ["volume", "Traded volume", (row: Row) => row.volume == null ? "—" : integer.format(row.volume)],
  ["delivery_quantity", "Deliverable shares", (row: Row) => row.delivery_quantity == null ? "—" : integer.format(row.delivery_quantity)],
  ["regular_volume_ratio", "Traded Volume vs 20D", (row: Row) => format(row.regular_volume_ratio, "×")],
  ["regular_quantity_ratio", "Delivery Quantity vs 20D", (row: Row) => format(row.regular_quantity_ratio, "×")],
] as const;
const weightedDeliveryColumn = ["weighted_delivery_20", "Weighted Delivery % · 20D",
  (row: Row) => format(row.weighted_delivery_20, "%")] as const;
const deliveryActivityColumns = [
  ["regular_quantity_ratio", "Delivery Quantity vs 20D", (row: Row) => format(row.regular_quantity_ratio, "×")],
  ["delivery_pct", "Session Delivery %", (row: Row) => format(row.delivery_pct, "%")],
  weightedDeliveryColumn,
  deliveryColumns[0],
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
const volumeColumns = [
  ["close", "Close ₹", (row: Row) => format(row.close)],
  ["volume", "Traded volume", (row: Row) => row.volume == null ? "—" : integer.format(row.volume)],
  ["cmf", "CMF 21", (row: Row) => row.cmf == null ? "—" : cmfValue.format(row.cmf)],
] as const;
const priorCmfColumn = ["previous_cmf", "Previous CMF 21", (row: Row) =>
  row.previous_cmf == null ? "—" : cmfValue.format(row.previous_cmf)] as const;
const rsiColumns = (period: number) => [
  ["close", "Close ₹", (row: Row) => format(row.close)],
  ["rsi", `RSI ${period}`, (row: Row) => format(row.rsi)],
  ["previous_rsi", `Previous RSI ${period}`, (row: Row) => format(row.previous_rsi)],
] as const;
const trendValue = (value: number | null | undefined) => value == null ? "—" : cmfValue.format(value);
const trendColumns = (card: Card | undefined) => [
  ["close", "Close ₹", (row: Row) => format(row.close)],
  ["trend_value", card?.value_label ?? "Indicator", (row: Row) => trendValue(row.trend_value)],
  ["previous_trend_value", `Previous ${card?.value_label ?? "indicator"}`, (row: Row) => trendValue(row.previous_trend_value)],
] as const;
const trendReferenceColumn = (label: string) =>
  ["trend_reference", label, (row: Row) => trendValue(row.trend_reference)] as const;
const candleColumns = ohlcColumns.filter(([key]) => key !== "reference_level");
const orbColumns = [
  ["close", "Minute close ₹", (row: Row) => format(row.close)],
  ["range_high", "Opening high ₹", (row: Row) => format(row.range_high)],
  ["range_low", "Opening low ₹", (row: Row) => format(row.range_low)],
] as const;
const relativeVolumeColumn = ["relative_volume", "Relative volume", (row: Row) => format(row.relative_volume, "×")] as const;
const volumeShockerColumns = [
  relativeVolumeColumn,
  ["close", "Last price ₹", (row: Row) => format(row.close)],
  ["volume", "Traded volume", (row: Row) => row.volume == null ? "—" : integer.format(row.volume)],
] as const;
const vwapColumns = [
  ["close", "15m close ₹", (row: Row) => format(row.close)],
  ["vwap", "Session VWAP ₹", (row: Row) => format(row.vwap)],
  ["previous_close", "Previous 15m close ₹", (row: Row) => format(row.previous_close)],
  ["previous_vwap", "Previous session VWAP reading ₹", (row: Row) => format(row.previous_vwap)],
] as const;
type Metric = (typeof deliveryColumns | typeof deliveryActivityColumns | typeof ohlcColumns | typeof volumeColumns | ReturnType<typeof rsiColumns> | ReturnType<typeof trendColumns> | typeof orbColumns | typeof volumeShockerColumns | typeof vwapColumns)[number][0] | "previous_cmf" | "trend_reference";

export function EodScreenerSection({ family, indices, indicesError, savedOnly }: {
  family: Family; indices: IndexValue[]; indicesError: string | null; savedOnly: boolean;
}) {
  const isDelivery = family === "delivery";
  const isVwap = family === "vwap";
  const isVolume = family === "volume";
  const isTrend = family === "trend";
  const isRsi = family === "oscillators";
  const isCandlestick = family === "candlestick";
  const isPriceAction = family === "price-action";
  const familyLabel = {
    vwap: "VWAP", oscillators: "Overbought / Sold", delivery: "Delivery", volume: "Volume Based", ohlc: "OHLC",
    trend: "Trend Indicator", "price-action": "Price Action", candlestick: "Candlestick Patterns",
  }[family];
  const savedKey = `jovado.technical-screener.${family}.saved.v1`;
  const [dailyCards, setCards] = useState<Card[] | null>(null);
  const [hourlyCards, setHourlyCards] = useState<Card[] | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [catalogRefresh, setCatalogRefresh] = useState(0);
  const [selected, setSelected] = useState<Settings | null>(null);
  const [timeframe, setTimeframe] = useState<Timeframe>("1D");
  const activeTimeframe = selected ? selected.timeframe ?? "1D" : timeframe;
  const isGap = family === "ohlc" && !!selected && gapConditions.has(selected.condition);
  const isOrb = isPriceAction && selected?.condition === openingRange;
  const isVolumeShocker = isVolume && selected?.condition === volumeShocker;
  const isDeliveryActivity = isDelivery && selected?.condition === deliveryActivity;
  const supportsHourly = isRsi || isPriceAction || isCandlestick;
  const isHourly = supportsHourly && !isOrb && activeTimeframe === "1H";
  const cards = isPriceAction && isHourly && (!savedOnly || selected) ? hourlyCards : dailyCards;
  const selectedCard = cards?.find(card => card.id === selected?.condition);
  const comparisonCondition = selected?.condition === previousDayHighBreakout
    ? stockezeePreviousDayHigh : selected?.condition;
  const rsiPeriod = selectedCard?.period ?? 14;
  const sessionLabel = isVwap ? "15M CLOSE" : isOrb || isVolumeShocker ? "INTRADAY" : isHourly ? "1H CLOSE" : "EOD";
  const columns = isVwap ? vwapColumns : isOrb ? (selected?.volumeShocker ? [...orbColumns, relativeVolumeColumn] : orbColumns) : isVolumeShocker ? volumeShockerColumns : isCandlestick ? candleColumns : isRsi ? rsiColumns(rsiPeriod) : isDelivery
    ? isDeliveryActivity ? deliveryActivityColumns
      : selected?.condition === deliveryAbove20d ? [...deliveryColumns, weightedDeliveryColumn]
      : deliveryColumns
    : isVolume
    ? selected?.condition.endsWith("_cross") ? [...volumeColumns, priorCmfColumn] : volumeColumns
    : isTrend
      ? selectedCard?.reference_label
        ? [...trendColumns(selectedCard), trendReferenceColumn(selectedCard.reference_label)]
        : trendColumns(selectedCard)
      : ohlcColumns;
  const [saved, setSaved] = useState<Settings[]>([]);
  const [saveError, setSaveError] = useState("");
  const [data, setData] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [search, setSearch] = useState("");
  const [group, setGroup] = useState("");
  const [symbolSearch, setSymbolSearch] = useState("");
  const [status, setStatus] = useState("MATCH");
  const [quantityOnly, setQuantityOnly] = useState(true);
  const [sort, setSort] = useState<{ key: Metric; descending: boolean }>({ key: isVwap ? "close" : isRsi ? "rsi" : isDelivery ? "delivery_pct" : isVolume ? "cmf" : isTrend ? "trend_value" : "change_pct", descending: true });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const groups = Array.from(new Set(cards?.map(card => card.group)));
  const isReversal = selected?.condition === reversal || selected?.condition === earlyReversal;
  const supportsEarly = cards?.some(card => card.id === earlyReversal);
  const grouped = useMemo(() => groupUniverseIndices(indices), [indices]);

  useEffect(() => {
    const controller = new AbortController();
    apiFetch<{ families: { id: string; conditions: Card[]; hourly_conditions?: Card[] }[] }>("/api/technical-screener/catalog", { signal: controller.signal })
      .then(result => {
        const entry = result.families.find(item => item.id === family);
        if (!entry) throw new Error(`${familyLabel} conditions are unavailable. Check that TradON is up to date.`);
        if (!controller.signal.aborted) {
          setCards(entry.conditions);
          setHourlyCards(entry.hourly_conditions ?? null);
          setCatalogError("");
        }
      }).catch(err => { if (!controller.signal.aborted) setCatalogError(err.message); });
    return () => controller.abort();
  }, [catalogRefresh, family, familyLabel]);

  useEffect(() => {
    try {
      const value = JSON.parse(localStorage.getItem(savedKey) ?? "[]");
      if (Array.isArray(value)) {
        const settings = value.filter((item): item is Settings => item && typeof item.condition === "string" && typeof item.index === "string" &&
          (item.timeframe === undefined || item.timeframe === "1D" || item.timeframe === "1H"))
          .map(item => {
            const replacement = isDelivery ? legacyDeliveryCards.get(item.condition)
              : isPriceAction && item.condition === stockezeePreviousDayHigh ? previousDayHighBreakout : undefined;
            return replacement ? { ...item, condition: replacement } : item;
          });
        setSaved(settings.filter((item, index) => settings.findIndex(other => isSame(item, other)) === index));
      }
    } catch { /* Invalid saved settings can be ignored. */ }
  }, [isDelivery, isPriceAction, savedKey]);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    const query = new URLSearchParams({ condition: selected.condition, index_name: selected.index });
    if (isGap && selected.eqOnly) query.set("eq_only", "true");
    if (supportsHourly && !isOrb) query.set("timeframe", activeTimeframe);
    if (isOrb) {
      query.set("opening_minutes", selected.openingMinutes ?? "15");
      if (selected.volumeShocker) query.set("volume_shocker", "true");
    }
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function load(first: boolean) {
      try {
        if (first || document.visibilityState === "visible") {
          const result = await apiFetch<Result>(`/api/technical-screener/${family}?${query}`, { signal: controller.signal });
          if (!controller.signal.aborted) { setData(result); setError(""); }
        }
      } catch (err: unknown) {
        if (!controller.signal.aborted) {
          setData(null);
          setError(err instanceof Error ? err.message : "Results could not load.");
        }
      } finally {
        if ((isHourly || isOrb || isVolumeShocker || isVwap) && !controller.signal.aborted) timer = setTimeout(() => void load(false), 60_000);
      }
    }

    void load(true);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [selected, refresh, family, supportsHourly, isHourly, isOrb, isVolumeShocker, isGap, isVwap, activeTimeframe]);

  const rows = useMemo(() => (data?.rows ?? [])
    .filter(row => (status === "ALL" || (isDeliveryActivity && status === "DATA_REQUIRED"
      ? !row.outside_jovado_universe && (row.jovado_status ?? row.status) === "DATA_REQUIRED"
      : status === row.status)) &&
      (!isDeliveryActivity || !quantityOnly || status !== "MATCH" ||
        (row.regular_quantity_ratio ?? 0) >= quantityThreshold || row.stockezee_quantity_match) &&
      `${row.symbol} ${row.name ?? ""}`.toLowerCase().includes(symbolSearch.trim().toLowerCase()))
    .sort((a, b) => {
      const left = a[sort.key], right = b[sort.key];
      if (left == null && right == null) return a.symbol.localeCompare(b.symbol);
      if (left == null) return 1;
      if (right == null) return -1;
      return (sort.descending ? right - left : left - right) || a.symbol.localeCompare(b.symbol);
    }), [data, isDeliveryActivity, quantityOnly, sort, status, symbolSearch]);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const offset = (currentPage - 1) * pageSize;

  function open(settings: Settings) {
    setData(null);
    setError("");
    setPage(1);
    setSelected({ ...settings, eqOnly: gapConditions.has(settings.condition) && Boolean(settings.eqOnly) });
    if (isDelivery && settings.condition === deliveryActivity && !isDeliveryActivity) {
      setSort({ key: "regular_quantity_ratio", descending: true });
      setQuantityOnly(true);
      setStatus("MATCH");
    } else if (isDeliveryActivity && settings.condition !== deliveryActivity) {
      setSort({ key: "delivery_pct", descending: true });
    }
    if (isRsi && sort.key === "rsi") {
      setSort({ key: "rsi", descending: !settings.condition.includes("below") });
    }
    if (isTrend && sort.key === "trend_reference" && !cards?.find(card => card.id === settings.condition)?.reference_label) {
      setSort({ key: "trend_value", descending: true });
    }
    if (isVolume && settings.condition === volumeShocker) {
      setSort({ key: "relative_volume", descending: true });
    } else if (isVolume && (sort.key === "cmf" || isVolumeShocker)) {
      setSort({ key: "cmf", descending: !/selling|bearish/.test(settings.condition) });
    }
    if (isPriceAction && (settings.condition === openingRange) !== isOrb) {
      setSort({ key: settings.condition === openingRange ? "close" : "change_pct", descending: true });
    }
  }

  function chooseTimeframe(next: Timeframe) {
    if (next === activeTimeframe) return;
    setTimeframe(next);
    if (!selected) return;
    const { condition } = selected;
    if (next === "1H" && (condition === previousDayHighBreakout || condition === previousDayLowBreakout)) {
      setSelected(null);
      return;
    }
    open({ ...selected, timeframe: next });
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
      ["Symbol", "Signal date", ...((supportsHourly && !isOrb || isVwap) ? ["Timeframe", "Candle close time"] : []),
        ...(isOrb ? ["Opening range minutes", "Candle close time", "Direction"] : []),
        "Condition", "Universe", ...(isGap ? ["NSE series"] : []), ...(!isDelivery && !isOrb && !isVwap ? ["Reference from", "Reference to"] : []),
        ...columns.map(([, label]) => label),
        ...(isDelivery ? ["Weighted 5D Delivery %", "Weighted 15D Delivery %", "Valid prior sessions", "NSE quantity prior sessions", "Session quantity source"] : []),
        ...(isDeliveryActivity ? ["TradON status", "StockeZee quantity match", "StockeZee percentage match"] : []),
        "Status", "Reason"],
      ...rows.map(row => [row.symbol, data.as_of_date, ...((supportsHourly && !isOrb || isVwap) ? [isVwap ? "15m" : activeTimeframe, data.as_of_time] : []),
        ...(isOrb ? [selected?.openingMinutes ?? "15", data.as_of_time, row.direction] : []),
        selectedCard.title, selected?.index || "All stocks", ...(isGap ? [selected?.eqOnly ? "EQ" : "All eligible"] : []), ...(!isDelivery && !isOrb && !isVwap ? [data.reference_from, data.reference_to] : []),
        ...columns.map(([key]) => row[key]),
        ...(isDelivery ? [row.weighted_delivery_5, row.weighted_delivery_15, row.regular_delivery_observations, row.official_prior_delivery_observations, row.session_delivery_quantity_source] : []),
        ...(isDeliveryActivity ? [row.outside_jovado_universe ? "OUTSIDE_UNIVERSE" : row.jovado_status ?? row.status,
          row.stockezee_quantity_match ? "Yes" : "", row.stockezee_percentage_match ? "Yes" : ""] : []),
        row.status, row.reason]),
    ].map(row => row.map(quote).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8;" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    const interval = isVwap ? "-15m" : isOrb ? `-${selected?.openingMinutes ?? "15"}m` : isHourly ? "-1h" : "";
    anchor.download = `${family}-${selectedCard.id}${interval}-${data.as_of_date}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  function renderCard(defaultCard: Card, settings: Settings) {
    const card = settings.timeframe === "1H" ? hourlyCards?.find(item => item.id === defaultCard.id) ?? defaultCard : defaultCard;
    const isSaved = saved.some(item => isSame(item, settings));
    const bearish = card.bias === "bearish" || card.group === "Bearish Screener" || card.id.startsWith("close_below") || card.id === previousDayLowBreakout || card.id === "previous_day_low" || /^cmf_.*(selling|bearish)|^rsi_(?:fast_)?(?:above_70|below_40|cross_below_\d+|overbought_.*)$/.test(card.id);
    const signalStyle = card.bias === "neutral" ? "" : bearish ? styles.bearishCard : styles.bullishCard;
    return <article key={JSON.stringify(settings)} className={`${styles.card} ${signalStyle}`}>
      <button type="button" className={styles.cardMain} aria-label={card.title} onClick={() => {
        setSymbolSearch(""); setStatus("MATCH"); open(settings);
      }}>
        <h4>{card.title}</h4><p>{card.description}</p>
        <div className={styles.badges}><span>{settings.index || card.group}</span>{card.id === openingRange && <span>{settings.openingMinutes ?? "15"} min</span>}{settings.eqOnly && <span>EQ only</span>}</div>
        <div className={styles.cardFooter}><strong>View matching stocks <span aria-hidden="true">›</span></strong><small>NSE · {isVwap ? "15M CLOSE" : card.id === openingRange || card.id === volumeShocker ? "INTRADAY" : settings.timeframe === "1H" ? "1H CLOSE" : "EOD"}</small></div>
      </button>
      <button type="button" className={styles.star} aria-pressed={isSaved} aria-label={`${isSaved ? "Unsave" : "Save"} ${card.title}`} onClick={() => toggleSaved(settings)}>{isSaved ? "★" : "☆"}</button>
    </article>;
  }

  return <section aria-label={`${familyLabel} screener`}>
    {saveError && <p role="alert">{saveError}</p>}
    {catalogError && <p role="alert">{catalogError} <button type="button" onClick={() => { setCatalogError(""); setCatalogRefresh(n => n + 1); }}>Retry</button></p>}
    {supportsHourly && !isOrb && (!savedOnly || selected) && <div className={styles.timeframes} role="group" aria-label={`${familyLabel} timeframe`}>
      <button type="button" aria-pressed={activeTimeframe === "1D"} onClick={() => chooseTimeframe("1D")}>Daily</button>
      <button type="button" aria-pressed={activeTimeframe === "1H"} onClick={() => chooseTimeframe("1H")}>1H</button>
    </div>}
    {!cards && !catalogError && <p role="status">Loading {familyLabel} screeners…</p>}
    {cards && !selectedCard && <>
      <div className={styles.heading}>
        <div><p className={styles.eyebrow}>TECHNICAL SCREENERS · NSE · {sessionLabel}</p><h2>{savedOnly ? `Saved ${familyLabel} screeners` : `${familyLabel} Screener`}</h2>
          <p className={styles.secondary}>{isVwap ? "Find stocks crossing session VWAP on a completed 15-minute candle." : isRsi ? "Screen NSE stocks for momentum extremes, crossovers and swing rejections with RSI 14 or RSI Fast 7." : isTrend ? "Scan completed NSE sessions for MACD, ADX, Supertrend, Awesome Oscillator and Rate of Change signals." : isDelivery ? "Compare NSE delivery participation, volume and price across completed sessions." : isVolume
            ? "Screen completed NSE sessions for CMF 21 buying pressure, selling pressure, zero-line crosses and confirmed divergences."
            : isCandlestick ? "Find candle formations on completed NSE candles."
              : isPriceAction ? "Find narrow ranges and breakouts on completed candles."
                : "Screen completed NSE daily candles for price action and prior range closes."}</p></div>
        <span className={styles.source}>{cards.length} conditions · {isPriceAction && !isHourly ? "Daily + intraday" : sessionLabel}</span>
      </div>
      {!savedOnly && <div className={styles.toolbar}>
        <label className={styles.grow}>Search screeners<input value={search} onChange={event => setSearch(event.target.value)} placeholder={isRsi ? "Try ‘overbought’…" : isTrend ? "Try ‘divergence’…" : isDelivery ? "Try ‘delivery quantity’…" : isVolume ? "Try ‘buying pressure’…" : "Try ‘previous week’…"}/></label>
        <label>Screener group<select value={group} onChange={event => setGroup(event.target.value)}><option value="">All groups</option>{groups.map(name => <option key={name}>{name}</option>)}</select></label>
      </div>}
      {groups.filter(name => !group || savedOnly || name === group).map(name => {
        const groupCards = cards.filter(card => card.group === name &&
          (savedOnly ? saved.some(item => item.condition === card.id) : card.id !== earlyReversal && `${card.title} ${card.description}`.toLowerCase().includes(search.trim().toLowerCase())));
        if (!groupCards.length) return null;
        return <section key={name} className={styles.conditionGroup}>
          <div className={styles.groupHeading}><h3>{name}</h3></div>
          <div className={styles.cardGrid}>{groupCards.flatMap(card => savedOnly
            ? saved.filter(item => item.condition === card.id).map(item => renderCard(card, item))
            : [renderCard(card, { condition: card.id, index: "", ...(supportsHourly && card.id !== openingRange ? { timeframe } : {}) })])}</div>
        </section>;
      })}
      {savedOnly && !saved.length && <p className={styles.empty}>Use the star on a {familyLabel} card to save it.</p>}
      {!savedOnly && !cards.some(card => card.id !== earlyReversal && (!group || group === card.group) && `${card.title} ${card.description}`.toLowerCase().includes(search.trim().toLowerCase())) &&
        <p className={styles.empty}>No {familyLabel} screeners match your search.</p>}
    </>}
    {selected && selectedCard && <>
      <button type="button" className={styles.back} onClick={() => setSelected(null)}>← {familyLabel} screeners</button>
      <div className={styles.heading}>
        <div><p className={styles.eyebrow}>{familyLabel.toUpperCase()} · NSE · {sessionLabel}</p><h2>{selectedCard.title}</h2><p className={styles.secondary}>{selectedCard.description}</p></div>
        <button type="button" aria-pressed={saved.some(item => isSame(item, selected))} onClick={() => toggleSaved(selected)}>Save screener</button>
      </div>
      <div className={styles.switcher}><div><strong>SWITCH CONDITION</strong><span>{selectedCard.group}</span></div>
        <div className={styles.switchButtons}>{cards?.filter(card => card.id !== earlyReversal && card.group === selectedCard.group).map(card =>
          <button type="button" key={card.id} aria-pressed={card.id === selected.condition || (isReversal && card.id === reversal)} onClick={() => open({ ...selected, condition: card.id })}>{card.title}</button>)}</div>
      </div>
      {data?.as_of_date && comparisonCondition && (selectedCard.group === "StockeZee Compatibility" ||
        selected.condition === previousDayHighBreakout ||
        selected.condition === deliveryAbove20d || selected.condition === deliveryQuantitySpike) &&
        <StockeZeeComparison key={JSON.stringify([selected.condition, selected.index, data.as_of_date])}
          condition={comparisonCondition} universe={selected.index} session={data.as_of_date} stocks={data.rows} />}
      <div className={styles.resultPanel}>
        <div className={styles.toolbar}>
          <label>Rows per page<select value={pageSize} onChange={event => { setPageSize(Number(event.target.value)); setPage(1); }}>{[10, 25, 50, 100].map(size => <option key={size} value={size}>{size} rows</option>)}</select></label>
          {isOrb && <label>Opening range<select value={selected.openingMinutes ?? "15"}
            onChange={event => open({ ...selected, openingMinutes: event.target.value as OpeningMinutes })}>
            <option value="5">5 minutes</option><option value="15">15 minutes</option><option value="30">30 minutes</option>
          </select></label>}
          {isOrb && <label><input type="checkbox" checked={Boolean(selected.volumeShocker)}
            onChange={event => open({ ...selected, volumeShocker: event.target.checked })} /> Volume Shocker ≥2×</label>}
          {isReversal && supportsEarly && <label>Reversal stage
            <select value={selected.condition} onChange={event => open({ ...selected, condition: event.target.value })}>
              <option value={reversal}>Confirmed</option>
              <option value={earlyReversal}>Early</option>
            </select>
          </label>}
          <label className={styles.grow}>Search stocks<input value={symbolSearch} onChange={event => { setSymbolSearch(event.target.value); setPage(1); }} placeholder="Name or symbol…"/></label>
          <label>Universe<select aria-label="Screener universe" value={selected.index} onChange={event => open({ ...selected, index: event.target.value })}>
            <option value="">All stocks</option>{grouped.map(item => <optgroup key={item.category} label={item.category}>{item.indices.map(index => <option key={index.index_name}>{index.index_name}</option>)}</optgroup>)}
          </select></label>
          {isGap && <label>NSE series<select value={selected.eqOnly ? "eq" : "all"}
            onChange={event => open({ ...selected, eqOnly: event.target.value === "eq" })}>
            <option value="all">All eligible series</option>
            <option value="eq">NSE EQ series only</option>
          </select></label>}
          <button type="button" disabled={!rows.length} onClick={exportRows}>Export CSV</button>
          <button type="button" onClick={() => { setData(null); setError(""); setRefresh(n => n + 1); }}>Refresh</button>
        </div>
        {indicesError && <p role="alert" className={styles.coverage}>{indicesError}</p>}
        <div className={styles.tableTools}>
          <label>Results<select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
            <option value="MATCH">Matches</option><option value="DATA_REQUIRED">{isDeliveryActivity ? "TradON not evaluated" : "Not evaluated"}</option><option value="ALL">All records</option>
          </select></label>
          {isDeliveryActivity && status === "MATCH" && <label>Delivery view
            <select value={quantityOnly ? "quantity" : "all"} onChange={event => { setQuantityOnly(event.target.value === "quantity"); setPage(1); }}>
              <option value="quantity">Quantity shortlist</option>
              <option value="all">All delivery matches</option>
            </select>
          </label>}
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
              <td><details><summary>{row.stockezee_match ? (row.jovado_status === "MATCH" ? "TradON + StockeZee" : "StockeZee match") : row.direction && row.status === "MATCH" ? `${row.direction} opening range` : row.status === "MATCH" ? "Matched" : row.status === "NO_MATCH" ? "Not matched" : "Not evaluated"}</summary>
                {row.stockezee_match && row.jovado_status === "DATA_REQUIRED" && <p>TradON {isDeliveryActivity ? "delivery data" : "candle data"} unavailable.</p>}
                {row.reason && <p>{row.reason}</p>}
                {row.opening_range_source && <p>Opening range from {row.opening_range_source}</p>}
                {row.volume_as_of && <p>Volume observed {hourlyClock.format(new Date(row.volume_as_of))} IST · {row.relative_volume_sessions ?? 0} history sessions</p>}
                {row.signal_candles && <ul aria-label="Candle values, oldest first">
                  {row.signal_candles.map(candle => <li key={candle.date}>
                    <strong>{isHourly ? `${hourlyClock.format(new Date(candle.date))} IST` : candle.date}</strong>{" · "}
                    {candle.close == null ? "Candle unavailable" : <>
                      {(isReversal || isCandlestick) && <>Open {format(candle.open)} · High {format(candle.high)} · Low {format(candle.low)} · </>}
                      Close {format(candle.close)} · Volume {candle.volume == null ? "Unavailable" : integer.format(candle.volume)}
                    </>}
                  </li>)}
                </ul>}
                {!!row.pivots?.length && <ul aria-label="Price pivots, oldest first">
                  {row.pivots.map(pivot => <li key={pivot.date}>
                    <strong>{pivot.date}</strong> · Price ₹{format(pivot.price)} · CMF {cmfValue.format(pivot.cmf)}
                  </li>)}
                </ul>}
                {!!row.trend_pivots?.length && <ul aria-label="Price pivots, oldest first">
                  {row.trend_pivots.map(pivot => <li key={pivot.date}>
                    <strong>{pivot.date}</strong> · Price ₹{format(pivot.price)} · {selectedCard.value_label} {trendValue(pivot.value)}
                  </li>)}
                </ul>}
                {isDelivery && <>
                  <p>Prior weighted Delivery % · 5D {format(row.weighted_delivery_5, "%")} · 15D {format(row.weighted_delivery_15, "%")} · 20D {format(row.weighted_delivery_20, "%")}</p>
                  {row.regular_delivery_observations != null && <p>Valid prior sessions · {row.regular_delivery_observations} of 20 · {row.official_prior_delivery_observations ?? 0} with NSE quantity</p>}
                  {isDeliveryActivity && <>
                    <p>Delivery % vs weighted 20D · {format(row.delivery_pct_ratio, "×")}</p>
                    <p>Traded volume vs 20D · {format(row.regular_volume_ratio, "×")}</p>
                    <p>Deliverable shares{row.session_delivery_quantity_source === "ESTIMATED" ? " (estimated)" : ""} · {row.delivery_quantity == null ? "—" : integer.format(row.delivery_quantity)}</p>
                    {row.stockezee_quantity_match && <p>StockeZee quantity match.</p>}
                    {row.stockezee_percentage_match && <p>StockeZee delivery percentage match.</p>}
                  </>}
                </>}
                {selected.condition === "rising_3" && <p>Delivery, oldest first · {row.recent_delivery?.map(value => format(value, "%")).join(" → ")}</p>}
              </details></td>
            </tr>)}
          </tbody></table></div>
          {data.notice ? <p className={styles.empty} role="status">{data.notice}</p>
            : !rows.length && <p className={styles.empty}>No records for this selection.</p>}
          <p className={styles.coverage}>NSE {sessionLabel} · {data.as_of_time
            ? `${hourlyClock.format(new Date(data.as_of_time))} IST${data.as_of_duration_minutes === 55 ? " (Muhurat 55-minute close)" : ""}`
            : data.as_of_date ?? "No completed candle"} · {data.local_coverage
              ? `TradON evaluated ${data.local_coverage.evaluated} of ${data.local_coverage.total} · ${data.local_coverage.matches} local matches · ${data.local_coverage.needs_data} locally not evaluated · ${data.coverage.matches} combined matches`
              : `${data.coverage.evaluated} of ${data.coverage.total} evaluated · ${data.coverage.matches} matches · ${data.coverage.needs_data} not evaluated`}</p>
          {data.reference_from && <p className={styles.coverage}>{isHourly ? "Reference candle closes" : "Reference sessions"} · {isHourly && data.reference_to
            ? `${hourlyClock.format(new Date(data.reference_from))} to ${hourlyClock.format(new Date(data.reference_to))} IST`
            : `${data.reference_from} to ${data.reference_to}`}</p>}
          {data.expected_date && data.expected_date !== data.as_of_date && <p className={styles.coverage}>Awaiting stored data for the completed {data.expected_date} session.</p>}
        </>}
      </div>
      <details className={styles.method}><summary>About this calculation</summary>
        <p>{isVwap ? "Session VWAP is estimated from completed 15-minute candles using (High + Low + Close) ÷ 3, weighted by traded volume. The calculation restarts at the session open." : isRsi
          ? isHourly
            ? `Hourly RSI ${rsiPeriod} uses Wilder smoothing on 120 completed Upstox candle closes. Results refresh every minute while this page is visible.`
            : `Daily RSI ${rsiPeriod} uses Wilder smoothing and up to 120 completed NSE sessions. For recently listed stocks, the calculation starts at listing when enough closes are available.`
          : isTrend
          ? "Calculations use up to 150 completed NSE daily candles. Divergences use two candles on each side to confirm a price pivot and compare with the preceding pivot within 20 sessions."
          : isDelivery
          ? "Delivery quantities use the stored NSE daily cash file. Where historical NSE quantity is unavailable, the estimate uses traded volume × delivery percentage ÷ 100."
          : isVolumeShocker
            ? "Compares current cumulative volume with volume at the same time of day, using at least five complete historical sessions. Uses the same coverage as Home Unusual volume."
          : isVolume
            ? "CMF 21 is the sum of money flow volume divided by total traded volume over 21 completed sessions. Pressure bands use the stated TradON thresholds. A divergence compares CMF at two price pivots. Each pivot needs two completed candles on both sides, and the preceding pivot must be within 20 sessions."
            : isOrb ? "Upstox minute candles supply the opening range and the latest completed close. An available completed Upstox 15-minute candle fills an incomplete 15-minute opening range. The optional volume filter uses the current relative-volume observation."
              : isHourly ? "Uses completed 1H candles with verified open, high, low and close. Results refresh every minute while this page is visible."
              : isCandlestick ? "Daily results include TradON patterns and available StockeZee matches from the same session. The Details column identifies StockeZee matches. Candle values shown here come from TradON."
                : "OHLC values come from the stored NSE daily cash file. All scheduled sessions in a reference window are required."}</p>
        <p>{isVwap ? "A crossover compares each of the last two completed candles with its own VWAP reading. Incomplete candle history is shown as Not evaluated." : isDeliveryActivity ? "The quantity shortlist includes TradON ratios of 1.5× or higher and available StockeZee quantity matches for the same session. All delivery matches also includes percentage matches. The 20D figures use the same 20 valid prior regular sessions." : isRsi ? "Crossovers compare the latest completed candle with the preceding completed candle. Missing closes are shown as Not evaluated." : isTrend ? "Crossovers compare the latest completed session with the previous session. Missing or invalid required candles are shown as Not evaluated." : isVolume ? "The latest CMF window includes the signal session. Missing required price or volume is shown as Not evaluated." : "Baselines exclude the current session. Missing required observations are reported separately from failed conditions."}</p>
      </details>
    </>}
  </section>;
}
