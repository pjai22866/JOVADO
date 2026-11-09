"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { groupUniverseIndices } from "@/lib/screener-library";
import { HOURLY_SMA_PERIODS, SMA_PERIODS } from "@/lib/sma-cards";
import {
  getCustomSmaResults, type CustomSmaResponse, type CustomSmaSettings,
  type SmaOperand, type SmaOperator, type SmaRule, type SmaTimeframe,
} from "@/lib/technical-screener";
import type { IndexValue } from "@/lib/api";
import styles from "./screener-library.module.css";

const storageKey = "jovado.technical-screener.custom-sma.v1";
const operators: Record<SmaOperator, string> = {
  above: "Above", below: "Below", cross_above: "Crosses above",
  cross_below: "Crosses below", near_above: "Just above", near_below: "Just below",
};
const close: SmaOperand = { kind: "price" };
const sma = (value: number): SmaOperand => ({ kind: "sma", value });
const rule = (left: SmaOperand, operator: SmaOperator, right: SmaOperand): SmaRule =>
  ({ left, operator, right, proximity_pct: 1 });
const example: CustomSmaSettings = {
  timeframe: "1D", index_name: "", base: rule(close, "above", sma(200)),
  filters: [rule(close, "above", sma(50))], filter_mode: "AND",
  trigger: rule(sma(20), "cross_above", sma(50)),
};
const clock = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
const dateLabel = (data: CustomSmaResponse) => data.as_of_time ? `${clock.format(new Date(data.as_of_time))} IST` : data.as_of_date ?? "Unavailable";
const labelOperand = (operand: SmaOperand) =>
  operand.kind === "price" ? "Close" : operand.kind === "sma" ? `SMA ${operand.value}` : `₹${operand.value}`;
const labelRule = (item: SmaRule) => `${labelOperand(item.left)} ${operators[item.operator].toLowerCase()} ${labelOperand(item.right)}`;
const number = (value?: number | null) => value == null ? "—" : value.toLocaleString("en-IN", { maximumFractionDigits: 4 });

type Saved = { name: string; settings: CustomSmaSettings };

function OperandEditor({ name, operand, periods, onChange }: {
  name: string; operand: SmaOperand; periods: readonly number[]; onChange: (operand: SmaOperand) => void;
}) {
  return <>
    <label>{name}<select value={operand.kind === "fixed" ? "fixed" : operand.kind === "price" ? "price" : String(operand.value)} onChange={event => {
      const value = event.target.value;
      onChange(value === "price" ? close : value === "fixed" ? { kind: "fixed" } : sma(Number(value)));
    }}>
      <option value="price">Closing price</option>
      {periods.map(period => <option key={period} value={period}>SMA {period}</option>)}
      <option value="fixed">Fixed price</option>
    </select></label>
    {operand.kind === "fixed" && <label>{name} fixed price (₹)<input type="number" min="0.0001" step="any" required value={operand.value ?? ""} onChange={event => onChange({ kind: "fixed", value: event.target.value ? Number(event.target.value) : undefined })}/></label>}
  </>;
}

function RuleEditor({ title, item, periods, onChange, onRemove, trigger = false }: {
  title: string; item: SmaRule; periods: readonly number[]; onChange: (item: SmaRule) => void;
  onRemove: () => void; trigger?: boolean;
}) {
  const choices = (Object.keys(operators) as SmaOperator[]).filter(operator => !trigger || operator.startsWith("cross_"));
  return <fieldset className={styles.customRule}>
    <legend>{title}</legend>
    <div className={styles.toolbar}>
      <OperandEditor name="Value" operand={item.left} periods={periods} onChange={left => onChange({ ...item, left })}/>
      <label>Condition<select value={item.operator} onChange={event => onChange({ ...item, operator: event.target.value as SmaOperator })}>{choices.map(op => <option key={op} value={op}>{operators[op]}</option>)}</select></label>
      <OperandEditor name="Compare with" operand={item.right} periods={periods} onChange={right => onChange({ ...item, right })}/>
      {item.operator.startsWith("near_") && <label>Distance (%)<input type="number" min=".01" max="10" step="any" required value={item.proximity_pct || ""} onChange={event => onChange({ ...item, proximity_pct: Number(event.target.value) })}/></label>}
      <button type="button" onClick={onRemove} aria-label={`Remove ${title}`}>Remove</button>
    </div>
  </fieldset>;
}

export function CustomSmaSection({ indices, indicesError }: { indices: IndexValue[]; indicesError: string | null }) {
  const [settings, setSettings] = useState<CustomSmaSettings>(example);
  const [name, setName] = useState("");
  const [saved, setSaved] = useState<Saved[]>([]);
  const [saveMessage, setSaveMessage] = useState("");
  const [active, setActive] = useState<CustomSmaSettings | null>(null);
  const [data, setData] = useState<CustomSmaResponse | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("MATCH");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const periods: readonly number[] = settings.timeframe === "1H" ? HOURLY_SMA_PERIODS : SMA_PERIODS;
  const edited = active !== null && JSON.stringify(active) !== JSON.stringify(settings);
  const grouped = groupUniverseIndices(indices);
  const rows = (data?.rows ?? []).filter(row => (status === "ALL" || status === row.status) &&
    `${row.symbol} ${row.name ?? ""}`.toLowerCase().includes(search.trim().toLowerCase()));
  const lastPage = Math.max(1, Math.ceil(rows.length / 10));
  const currentPage = Math.min(page, lastPage);
  const rules = [active?.base, ...(active?.filters ?? []), active?.trigger].filter((item): item is SmaRule => item != null);

  useEffect(() => {
    try {
      const value: Saved[] = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
      if (Array.isArray(value)) setSaved(value);
    } catch { /* Browser storage is optional. */ }
  }, []);
  useEffect(() => {
    if (!active) return;
    const request = active;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function refresh(first: boolean) {
      try {
        if (first || document.visibilityState === "visible") {
          const response = await getCustomSmaResults(request, controller.signal);
          if (!controller.signal.aborted) { setData(response); setError(""); }
        }
      } catch (err) {
        if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Results could not load.");
      } finally {
        if (!controller.signal.aborted && request.timeframe === "1H") timer = setTimeout(() => void refresh(false), 60_000);
      }
    }
    void refresh(true);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active]);

  function patch(update: Partial<CustomSmaSettings>) {
    setSettings(current => ({ ...current, ...update }));
    setSaveMessage("");
  }
  function changeTimeframe(timeframe: SmaTimeframe) {
    const approved: readonly number[] = timeframe === "1H" ? HOURLY_SMA_PERIODS : SMA_PERIODS;
    const everyRule = [settings.base, ...settings.filters, settings.trigger];
    const invalid = everyRule.some(item => item && [item.left, item.right].some(operand => operand.kind === "sma" && !approved.includes(operand.value ?? 0)));
    patch({ timeframe });
    if (invalid) setSaveMessage("Replace any Daily-only SMA before running this 1H filter.");
  }
  const allRules = [settings.base, ...settings.filters, settings.trigger].filter((item): item is SmaRule => item !== null);
  const invalid = allRules.find(item => {
    const operands = [item.left, item.right];
    return operands.some(o => o.kind === "fixed" ? !o.value || o.value <= 0 : o.kind === "sma" && !periods.includes(o.value ?? 0))
      || (item.left.kind === item.right.kind && (item.left.value === item.right.value || item.left.kind === "fixed"))
      || (item.operator.startsWith("near_") && !(item.proximity_pct > 0 && item.proximity_pct <= 10));
  });
  const issue = allRules.length === 0 ? "Add a rule to run a filter." : invalid ? "Check the rule values. Use different operands and periods available for this timeframe." : "";
  function save() {
    if (issue || !name.trim()) { setSaveMessage(issue || "Enter a filter name."); return; }
    const next = [...saved.filter(item => item.name !== name.trim()), { name: name.trim(), settings }];
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
      setSaved(next);
      setSaveMessage(`Saved ${name.trim()} in this browser.`);
    } catch { setSaveMessage("This browser could not save the filter."); }
  }
  function run() {
    if (issue) return;
    setData(null);
    setError("");
    setPage(1);
    setActive({ ...settings });
  }
  return <section aria-label="Custom SMA">
    <div className={styles.heading}><div><p className={styles.eyebrow}>NSE · CUSTOM SCREENER</p><h2>Build an SMA filter</h2><p className={styles.secondary}>Add a base, optional filters, and a fresh crossover trigger. Enabled sections must all pass.</p></div></div>
    <form className={styles.panel} onSubmit={event => { event.preventDefault(); run(); }}>
      <div className={styles.toolbar}>
        <label>Timeframe<select value={settings.timeframe} onChange={event => changeTimeframe(event.target.value as SmaTimeframe)}><option value="1D">Daily</option><option value="1H">1H</option></select></label>
        <label>Universe<select value={settings.index_name} onChange={event => patch({ index_name: event.target.value })}><option value="">All stocks</option>{grouped.map(group => <optgroup key={group.category} label={group.category}>{group.indices.map(index => <option key={index.index_name}>{index.index_name}</option>)}</optgroup>)}</select></label>
        <button type="button" onClick={() => patch({ ...example, timeframe: settings.timeframe, index_name: settings.index_name })}>Load SMA 200 example</button>
      </div>
      {indicesError && <p role="alert">{indicesError}</p>}
      {settings.base ? <RuleEditor title="Base condition" item={settings.base} periods={periods} onChange={base => patch({ base })} onRemove={() => patch({ base: null })}/> :
        <button type="button" onClick={() => patch({ base: example.base })}>Add base condition</button>}
      <div className={styles.toolbar}>
        {settings.filters.length > 1 && <label>Combine filters<select value={settings.filter_mode} onChange={event => patch({ filter_mode: event.target.value as "AND" | "OR" })}><option value="AND">All pass (AND)</option><option value="OR">Any passes (OR)</option></select></label>}
        <button type="button" disabled={settings.filters.length >= 8} onClick={() => patch({ filters: [...settings.filters, example.filters[0]] })}>Add extra filter</button>
      </div>
      {settings.filters.map((item, index) => <RuleEditor key={index} title={`Extra filter ${index + 1}`} item={item} periods={periods}
        onChange={updated => patch({ filters: settings.filters.map((other, position) => position === index ? updated : other) })}
        onRemove={() => patch({ filters: settings.filters.filter((_, position) => position !== index) })}/>)}
      {settings.trigger ? <RuleEditor title="Crossover trigger" item={settings.trigger} periods={periods} trigger onChange={trigger => patch({ trigger })} onRemove={() => patch({ trigger: null })}/> :
        <button type="button" onClick={() => patch({ trigger: example.trigger })}>Add crossover trigger</button>}
      <div className={styles.toolbar}>
        <label className={styles.grow}>Filter name<input value={name} maxLength={60} placeholder="e.g. Above SMA 200 + bullish crossover" onChange={event => setName(event.target.value)}/></label>
        <button type="button" onClick={save}>Save filter</button>
        <button type="submit" disabled={!!issue}>Run filter</button>
        {!!saved.length && <label>Saved custom filters<select value="" onChange={event => {
          const preset = saved.find(item => item.name === event.target.value);
          if (preset) { setName(preset.name); patch(preset.settings); }
        }}><option value="">Load a saved filter…</option>{saved.map(item => <option key={item.name}>{item.name}</option>)}</select></label>}
      </div>
      {issue && <p className={styles.secondary}>{issue}</p>}
      {saveMessage && <p className={styles.secondary} role="status">{saveMessage}</p>}
    </form>
    {active && <section aria-label="Custom SMA results" className={styles.customResults}>
      {edited && <p className={styles.secondary}>Showing the last run. Run the filter to apply your edits.</p>}
      {error && <p role="alert" className={styles.empty}>{error}</p>}
      {!data && !error && <p className={styles.empty} role="status">Calculating…</p>}
      {data && !error && <div className={styles.resultPanel}>
        <p className={styles.coverage}>{active.timeframe === "1H" ? (data.as_of_duration_minutes === 55 ? "Muhurat 55-minute close" : "1H target close") : "Daily data as of"} <strong>{dateLabel(data)}</strong> · {data.universe} · {data.coverage.evaluated} of {data.coverage.total} evaluated · {data.coverage.matches} matches · {data.coverage.needs_data} not evaluated</p>
        {active.timeframe !== "1H" && data.expected_date && data.expected_date !== data.as_of_date && <p className={styles.coverage}>Awaiting the official daily file for {data.expected_date}. Results shown use the stored session above.</p>}
        <div className={styles.toolbar}>
          <label>Results<select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}><option value="MATCH">Matches</option><option value="DATA_REQUIRED">Not evaluated</option><option value="ALL">All records</option></select></label>
          <label className={styles.grow}>Search stocks<input value={search} placeholder="Name or symbol…" onChange={event => { setSearch(event.target.value); setPage(1); }}/></label>
          <button type="button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>Prev</button>
          <span>{currentPage} / {lastPage}</span>
          <button type="button" disabled={currentPage === lastPage} onClick={() => setPage(currentPage + 1)}>Next</button>
        </div>
        <div className={styles.tableWrap}><table><thead><tr><th>Symbol</th><th>Close</th><th>Result</th></tr></thead><tbody>
          {rows.slice((currentPage - 1) * 10, currentPage * 10).map(row => <tr key={row.symbol}>
            <td><Link href={`/research/stock-profile/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></td>
            <td>{number(row.close)}</td>
            <td><details><summary>{row.status === "MATCH" ? "Matched" : row.status === "NO_MATCH" ? "Not matched" : "Not evaluated"}</summary>
              {row.rules.map((check, index) => <p key={index}>{labelRule(rules[index])} · {check.matched === null ? "Not evaluated" : check.matched ? "Passed" : "Failed"} · {number(check.lhs)} vs {number(check.rhs)}
                {check.previous_lhs != null && <> · previous {number(check.previous_lhs)} vs {number(check.previous_rhs)}</>}</p>)}
            </details></td>
          </tr>)}
        </tbody></table>{!rows.length && <p className={styles.empty}>{data.coverage.needs_data && !data.coverage.evaluated ? "Required history is missing. Choose Not evaluated to inspect the affected stocks." : "No results for this selection."}</p>}</div>
      </div>}
    </section>}
  </section>;
}
