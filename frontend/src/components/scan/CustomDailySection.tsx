"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import type { IndexValue } from "@/lib/api";
import { formatDisplayDate } from "@/lib/date-format";
import { groupUniverseIndices } from "@/lib/screener-library";
import {
  getCustomDailyCatalog, getCustomDailyResults, type CustomDailyResult, type CustomDailySettings,
  type DailyCatalog, type DailyCondition, type DailyMode, type DailyRule, type RuleCheck,
} from "@/lib/technical-screener";
import styles from "./screener-library.module.css";

const KEY = "jovado.technical-screener.custom-daily.v1";
const PAGE_SIZE = 15;
const NEW_RULE: DailyRule = { family: "sma", condition: "above", period: 20, long_period: 50, proximity_pct: 1 };
const EMPTY: CustomDailySettings = { mode: "AND", index_name: "", groups: [{ mode: "AND", rules: [NEW_RULE] }] };
const labels = { MATCH: "Passed", NO_MATCH: "Failed", DATA_REQUIRED: "Not evaluated" };
const count = (value: number) => value.toLocaleString("en-IN");
const day = (value?: string | null) => value ? formatDisplayDate(value) : "Unavailable";
const numeric = new Intl.NumberFormat("en-IN", { maximumSignificantDigits: 9 });
const metricNames: Record<string, string> = {
  lhs: "Value", rhs: "Reference", previous_lhs: "Previous value", previous_rhs: "Previous reference",
  delivery_pct: "Delivery %", weighted_delivery_20: "Weighted 20D Delivery %", weighted_delivery_5: "Weighted 5D Delivery %",
  regular_quantity_ratio: "Delivery quantity × 20D", regular_volume_ratio: "Traded volume × 20D",
  close: "Close", reference_level: "Reference", change_pct: "Price change %", open: "Open", high: "High", low: "Low",
  trend_value: "Indicator", trend_reference: "Reference", previous_trend_value: "Previous indicator",
  volume: "Volume", cmf: "CMF", previous_cmf: "Previous CMF", rsi: "RSI", previous_rsi: "Previous RSI",
  rs_vs_nifty: "RS vs Nifty 50 %", rs_vs_sector: "RS vs sector %", rank: "NSE rank", sector: "Sector",
};

type Saved = { id: string; name: string; settings: CustomDailySettings };
type Run = { settings: CustomDailySettings; data: CustomDailyResult };

function conditionFor(catalog: DailyCatalog, rule: DailyRule) {
  return catalog.families.find(family => family.id === rule.family)?.conditions.find(condition => condition.id === rule.condition);
}

function selectRule(family: string, condition: DailyCondition): DailyRule {
  if (family === "sma") return { ...NEW_RULE, condition: condition.id };
  const rule = { family, condition: condition.id };
  if (!condition.parameter) return rule;
  return { ...rule, threshold: condition.parameter === "rsi" ? 55 : 0 };
}

function ruleTitle(catalog: DailyCatalog, rule: DailyRule) {
  const condition = conditionFor(catalog, rule);
  const title = condition?.title ?? condition?.label ?? rule.condition;
  if (rule.family === "sma") {
    const periods = rule.condition.startsWith("ma_") ? `${rule.period} / ${rule.long_period}` : String(rule.period);
    return `${title} · ${periods}${rule.condition.startsWith("near_") ? ` within ${rule.proximity_pct}%` : ""}`;
  }
  return condition?.parameter ? `${title} ${rule.threshold}` : title;
}

function ModeSelect({ label, value, onChange }: { label: string; value: DailyMode; onChange: (mode: DailyMode) => void }) {
  return <label>{label}<select value={value} onChange={event => onChange(event.target.value === "OR" ? "OR" : "AND")}>
    <option value="AND">Match all (AND)</option><option value="OR">Match any (OR)</option>
  </select></label>;
}

function RuleEditor({ catalog, rule, update, remove, label }: {
  catalog: DailyCatalog; rule: DailyRule; update: (rule: DailyRule) => void; remove: () => void; label: string;
}) {
  const family = catalog.families.find(item => item.id === rule.family);
  const condition = conditionFor(catalog, rule);
  return <fieldset className={styles.customRule}>
    <legend>{label}</legend>
    <div className={styles.toolbar}>
      <label>Section<select value={rule.family} onChange={event => {
        const next = catalog.families.find(item => item.id === event.target.value);
        if (next?.conditions.length) update(selectRule(next.id, next.conditions[0]));
      }}>
        {!family && <option value={rule.family}>Unavailable section</option>}
        {catalog.families.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
      </select></label>
      <label className={styles.grow}>Condition<select value={rule.condition} onChange={event => {
        const next = family?.conditions.find(item => item.id === event.target.value);
        if (family && next) update(selectRule(family.id, next));
      }}>
        {!condition && <option value={rule.condition}>Unavailable condition</option>}
        {family?.conditions.map(item => <option key={item.id} value={item.id}>{item.title ?? item.label}</option>)}
      </select></label>
      {rule.family === "sma" && <>
        <label>SMA period<select value={rule.period} onChange={event => update({ ...rule, period: Number(event.target.value) })}>
          {catalog.periods.map(period => <option key={period}>{period}</option>)}
        </select></label>
        {rule.condition.startsWith("ma_") && <label>Long SMA<select value={rule.long_period} onChange={event => update({ ...rule, long_period: Number(event.target.value) })}>
          {catalog.periods.map(period => <option key={period}>{period}</option>)}
        </select></label>}
        {rule.condition.startsWith("near_") && <label>Distance (%)<input type="number" min=".01" max="10" step="any" value={rule.proximity_pct ?? ""} required
          onChange={event => update({ ...rule, proximity_pct: event.target.value === "" ? undefined : Number(event.target.value) })} /></label>}
      </>}
      {condition?.parameter && <label>Threshold<input type="number" step="any" required
        min={condition.parameter === "rsi" ? 0 : undefined} max={condition.parameter === "rsi" ? 100 : undefined}
        value={rule.threshold ?? ""} onChange={event => update({ ...rule, threshold: event.target.value === "" ? undefined : Number(event.target.value) })} /></label>}
      {rule.family === "ohlc" && ["gap_up", "gap_down"].includes(rule.condition) &&
        <label className={styles.check}><input type="checkbox" checked={!!rule.eq_only} onChange={event => update({ ...rule, eq_only: event.target.checked })} /> EQ shares only</label>}
      <button type="button" aria-label={`Remove ${label}`} onClick={remove}>Remove</button>
    </div>
    {condition?.description && <p className={styles.secondary}>{condition.description}</p>}
  </fieldset>;
}

function Evidence({ title, check }: { title: string; check: RuleCheck }) {
  const [status, reason, metrics] = check;
  return <p><strong>{title} · {labels[status]}</strong>
    {Object.entries(metrics).map(([key, value]) => <span key={key}> · {metricNames[key] ?? key} {typeof value === "number" ? numeric.format(value) : value}</span>)}
    {reason && <> · {reason}</>}
  </p>;
}

export function CustomDailySection({ indices, savedOnly, indicesError }: {
  indices: IndexValue[]; savedOnly: boolean; indicesError: string | null;
}) {
  const [catalog, setCatalog] = useState<DailyCatalog>();
  const [catalogError, setCatalogError] = useState("");
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [editorOpen, setEditorOpen] = useState(false);
  const [settings, setSettings] = useState(EMPTY);
  const [saved, setSaved] = useState<Saved[]>([]);
  const [loadedId, setLoadedId] = useState<string>();
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<Run>();
  const [status, setStatus] = useState("MATCH");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const currentRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    getCustomDailyCatalog(controller.signal)
      .then(value => { if (!controller.signal.aborted) { setCatalog(value); setCatalogError(""); } })
      .catch(err => { if (!controller.signal.aborted) setCatalogError(err.message); });
    return () => controller.abort();
  }, [catalogAttempt]);
  useEffect(() => {
    try {
      const entries: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
      if (Array.isArray(entries)) setSaved(entries.filter(entry =>
        typeof entry?.id === "string" && typeof entry?.name === "string" &&
        Array.isArray(entry.settings?.groups) && entry.settings.groups.every((group: { rules?: unknown }) => Array.isArray(group?.rules))
      ));
    } catch { /* An unreadable saved list does not block editing. */ }
    return () => currentRequest.current?.abort();
  }, []);

  const grouped = groupUniverseIndices(indices);
  const rules = settings.groups.flatMap(group => group.rules);
  const issue = settings.groups.some(group => group.rules.length === 0) ? "Add a rule to each group or remove the empty group."
    : !settings.groups.length ? "Add a rule group." : rules.some(rule => {
      if (!catalog) return true;
      const item = conditionFor(catalog, rule);
      if (!item) return true;
      if (item.parameter && (rule.threshold === undefined || !Number.isFinite(rule.threshold))) return true;
      if (item.parameter === "rsi" && (rule.threshold! < 0 || rule.threshold! > 100)) return true;
      if (rule.family !== "sma") return false;
      return (rule.condition.startsWith("ma_") && rule.period! >= rule.long_period!) ||
        (rule.condition.startsWith("near_") && !(rule.proximity_pct! >= .01 && rule.proximity_pct! <= 10));
    }) ? "Check the selected rules, SMA periods and thresholds." : "";
  const rows = result?.data.rows.filter(row => (status === "ALL" || status === row.status) &&
    row.symbol.includes(search.trim().toUpperCase())) ?? [];
  const maxPage = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const currentPage = Math.min(maxPage, page);
  const activeRules = result?.settings.groups.flatMap(group => group.rules) ?? [];
  const edited = result && JSON.stringify(result.settings) !== JSON.stringify(settings);

  function changeGroup(position: number, update: (group: CustomDailySettings["groups"][number]) => CustomDailySettings["groups"][number]) {
    setSettings(previous => ({ ...previous, groups: previous.groups.map((group, index) => index === position ? update(group) : group) }));
  }

  function writeSaved(next: Saved[], success: string) {
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
      setSaved(next);
      setMessage(success);
      return true;
    } catch {
      setMessage("This browser could not save the screener.");
      return false;
    }
  }

  function save(copy = false) {
    const title = name.trim();
    if (!title || issue) { setMessage(issue || "Enter a screener name."); return; }
    const id = !copy && loadedId ? loadedId : crypto.randomUUID();
    if (saved.some(item => item.id !== id && item.name.toLowerCase() === title.toLowerCase())) {
      setMessage("That name is already in Saved. Enter a different name.");
      return;
    }
    const entry = { id, name: title, settings };
    const next = saved.some(item => item.id === id) ? saved.map(item => item.id === id ? entry : item) : [...saved, entry];
    if (writeSaved(next, `Saved ${title} in this browser.`)) setLoadedId(id);
  }

  async function run(submission: CustomDailySettings) {
    currentRequest.current?.abort();
    const controller = new AbortController();
    currentRequest.current = controller;
    setPending(true);
    setError("");
    setResult(undefined);
    setPage(1);
    setStatus("MATCH");
    setSearch("");
    try {
      const data = await getCustomDailyResults(submission, controller.signal);
      if (!controller.signal.aborted) setResult({ settings: submission, data });
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "The custom scan could not load.");
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  function open(entry: Saved, runNow = false) {
    setName(entry.name);
    setSettings(entry.settings);
    setLoadedId(entry.id);
    setEditorOpen(true);
    setMessage("");
    if (runNow) void run(entry.settings);
  }

  return <section aria-label="Custom Daily screener">
    <div className={styles.heading}>
      <div><h2>{savedOnly ? "Saved custom screeners" : "Custom Screener Builder"}</h2>
        {!savedOnly && <p className={styles.secondary}>Combine rules from multiple sections on one completed Daily NSE session.</p>}
      </div><span className={styles.source}>Daily</span>
    </div>

    {savedOnly && <div className={styles.panel}>
      {!saved.length && <p className={styles.secondary}>No named custom screeners saved in this browser.</p>}
      {saved.map(entry => <div key={entry.id} className={styles.toolbar}>
        <strong>{entry.name}</strong>
        <button type="button" onClick={() => open(entry, true)} disabled={!catalog} aria-label={`Run ${entry.name}`}>Run</button>
        <button type="button" onClick={() => open(entry)} aria-label={`Edit ${entry.name}`}>Edit</button>
        <button type="button" onClick={() => {
          if (writeSaved(saved.filter(item => item.id !== entry.id), `Removed ${entry.name}.`) && loadedId === entry.id) setLoadedId(undefined);
        }} aria-label={`Remove saved ${entry.name}`}>Remove saved</button>
      </div>)}
    </div>}
    {catalogError && <div className={styles.panel}><p role="alert">{catalogError}</p><button type="button" onClick={() => { setCatalogError(""); setCatalogAttempt(value => value + 1); }}>Retry rule catalog</button></div>}
    {!catalog && !catalogError && <p className={styles.secondary} role="status">Loading Daily rule catalog…</p>}

    {catalog && (!savedOnly || editorOpen) && <form className={styles.panel} onSubmit={event => { event.preventDefault(); if (!issue) void run(settings); }}>
      <div className={styles.toolbar}>
        <label>Universe<select value={settings.index_name} onChange={event => setSettings(previous => ({ ...previous, index_name: event.target.value }))}>
          <option value="">All NSE stocks</option>{grouped.map(group => <optgroup key={group.category} label={group.category}>
            {group.indices.map(index => <option key={index.index_name}>{index.index_name}</option>)}
          </optgroup>)}
        </select></label>
        {settings.groups.length > 1 && <ModeSelect label="Combine groups" value={settings.mode} onChange={mode => setSettings(previous => ({ ...previous, mode }))} />}
        <button type="button" onClick={() => { setSettings(EMPTY); setName(""); setLoadedId(undefined); setMessage(""); }}>New setup</button>
      </div>
      {indicesError && <p role="alert">{indicesError}</p>}
      {settings.groups.map((group, groupIndex) => <fieldset className={styles.customRule} key={groupIndex}>
        <legend>Group {groupIndex + 1}</legend>
        <div className={styles.toolbar}>
          {group.rules.length > 1 && <ModeSelect label={`Combine rules in Group ${groupIndex + 1}`} value={group.mode}
            onChange={mode => changeGroup(groupIndex, previous => ({ ...previous, mode }))} />}
          <button type="button" onClick={() => changeGroup(groupIndex, previous => ({ ...previous, rules: [...previous.rules, NEW_RULE] }))}>Add rule</button>
          {settings.groups.length > 1 && <button type="button" onClick={() => setSettings(previous => ({ ...previous, groups: previous.groups.filter((_, index) => groupIndex !== index) }))}>Remove group {groupIndex + 1}</button>}
        </div>
        {group.rules.map((rule, ruleIndex) => <RuleEditor key={ruleIndex} catalog={catalog} rule={rule} label={`Rule ${groupIndex + 1}.${ruleIndex + 1}`}
          update={item => changeGroup(groupIndex, previous => ({ ...previous, rules: previous.rules.map((other, index) => index === ruleIndex ? item : other) }))}
          remove={() => changeGroup(groupIndex, previous => ({ ...previous, rules: previous.rules.filter((_, index) => ruleIndex !== index) }))} />)}
      </fieldset>)}
      <div className={styles.toolbar}>
        <button type="button" onClick={() => setSettings(previous => ({ ...previous, groups: [...previous.groups, { mode: "AND", rules: [NEW_RULE] }] }))}>Add rule group</button>
        {!savedOnly && saved.length > 0 && <label>Load saved screener<select value="" onChange={event => {
          const entry = saved.find(item => item.id === event.target.value);
          if (entry) open(entry);
        }}>
          <option value="">Choose a setup…</option>{saved.map(entry => <option key={entry.id} value={entry.id}>{entry.name}</option>)}
        </select></label>}
        <label className={styles.grow}>Screener name<input value={name} maxLength={80} onChange={event => { setName(event.target.value); setMessage(""); }} /></label>
        <button type="button" onClick={() => save()}>{loadedId ? "Save changes" : "Save as"}</button>
        {loadedId && <button type="button" onClick={() => save(true)}>Save as copy</button>}
        <button type="submit" disabled={!!issue || pending}>Run scan</button>
      </div>
      {issue && <p className={styles.secondary}>{issue}</p>}
    </form>}
    {message && <p role="status" className={styles.secondary}>{message}</p>}
    {pending && <p role="status" className={styles.empty}>Running Daily scan…</p>}
    {error && <p role="alert" className={styles.empty}>{error}</p>}
    {result && catalog && <section aria-label="Custom Daily results" className={styles.customResults}>
      {edited && <p className={styles.secondary}>Showing the last run. Run the scan to apply edits.</p>}
      <div className={styles.resultPanel}>
        {result.data.reason ? <p role="status" className={styles.coverage}>{result.data.reason} Expected {day(result.data.expected_date)} · Latest stored {day(result.data.latest_stored_date)}</p>
          : <>
            <p role="status" className={styles.coverage}>Completed Daily session <strong>{day(result.data.as_of_date)}</strong>
              {" · "}{result.settings.index_name || "All NSE stocks"} · {count(result.data.coverage.evaluated)} of {count(result.data.coverage.total)} evaluated
              {" · "}{count(result.data.coverage.matches)} matches · {count(result.data.coverage.needs_data)} not evaluated
            </p>
            <div className={styles.toolbar}>
              <label>Results<select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
                <option value="MATCH">Matches</option><option value="NO_MATCH">Not matched</option><option value="DATA_REQUIRED">Not evaluated</option><option value="ALL">All records</option>
              </select></label>
              <label className={styles.grow}>Search symbol<input value={search} onChange={event => { setSearch(event.target.value); setPage(1); }} /></label>
              <button type="button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>Prev</button>
              <span>{currentPage} / {maxPage}</span>
              <button type="button" disabled={currentPage === maxPage} onClick={() => setPage(currentPage + 1)}>Next</button>
            </div>
            {rows.length ? <div className={styles.tableWrap}><table aria-label="Daily stock matches">
              <thead><tr><th scope="col">Stock</th><th scope="col">Rules passed</th><th scope="col">Result and rule details</th></tr></thead>
              <tbody>{rows.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE).map(row => <tr key={row.symbol}>
                <td><Link href={`/research/stock-profile/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></td>
                <td className={styles.number}>{row.checks.filter(check => check[0] === "MATCH").length} / {row.checks.length}</td>
                <td><details><summary>{row.status === "MATCH" ? "Matched" : row.status === "NO_MATCH" ? "Not matched" : "Not evaluated"}</summary>
                  {row.checks.map((check, index) => <Evidence key={index} title={ruleTitle(catalog, activeRules[index])} check={check} />)}
                </details></td>
              </tr>)}</tbody>
            </table></div> : <p className={styles.empty}>No stocks in this result filter.</p>}
          </>}
      </div>
    </section>}
  </section>;
}
