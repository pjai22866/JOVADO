"use client";
import { useEffect, useState } from "react";
import { getCompanyFinancials, getFinancialSources, type FinancialSource, type CompanyFinancials } from "@/lib/api";
import { displayResearchDate } from "@/lib/research-snapshot";
import { formatFinancialValue, financialExactValue } from "@/lib/financial-format";
import { FinancialHealthPanel } from "./FinancialHealthPanel";
import { FinancialSourceComparison } from "./FinancialSourceComparison";
import { GlassCard } from "@/components/ui/GlassCard";

export function CompanyFinancialsTab({ symbol }: { symbol: string }) {
  const [data, setData] = useState<CompanyFinancials | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [period, setPeriod] = useState("annual");
  const [kind, setKind] = useState("income");
  const [allRows, setAllRows] = useState(false);
  const [selectedSource, setSelectedSource] = useState({symbol, id:""});
  const sourceId = selectedSource.symbol === symbol ? selectedSource.id : "";
  const [sources, setSources] = useState<{symbol: string; items: FinancialSource[]}>({symbol:"",items:[]});
  const [loadedKey, setLoadedKey] = useState("");
  useEffect(()=>{
    let active=true;
    const key=`${symbol}:${sourceId}`;
    const readSources=()=>getFinancialSources(symbol).then(value=>{if(active)setSources({symbol:value.symbol,items:value.sources});}).catch(()=>{});
    void readSources();
    getCompanyFinancials(symbol,sourceId || undefined).then(value=>{
      if(active){setData(value);setLoadedKey(key);setError(null);void readSources();}
    }).catch(()=>{if(active)setError("Financial statements could not be loaded. Try reopening this section.");});
    return()=>{active=false;};
  },[symbol,sourceId]);
  const current = data?.symbol === symbol && loadedKey === `${symbol}:${sourceId}` ? data : null;
  const availableSources = sources.symbol === symbol ? sources.items : [];
  const evidence = [...new Map((current?.provenance ?? []).map(item=>[item.source_url,item])).values()];
  const statement = current?.statements[`${period}_${kind}`];
  const currency = current?.currency;
  const rows = statement?.rows ?? [];
  const mainLabels = kind === "income" ? ["Total Revenue", "Operating Income", "Net Income", "Diluted EPS"] : kind === "balance" ? ["Total Assets", "Total Liabilities Net Minority Interest", "Stockholders Equity", "Total Debt", "Cash And Cash Equivalents"] : ["Operating Cash Flow", "Investing Cash Flow", "Financing Cash Flow", "Free Cash Flow"];
  const highlights = rows.filter(row=>mainLabels.includes(row.label));
  const displayed = allRows || !highlights.length ? rows : highlights;
  const withheldPeriods = new Set(Object.values(current?.statements ?? {}).flatMap(section=>Object.entries(section.period_metadata ?? {}).filter(([,meta])=>meta.withheld_metrics?.length).map(([date])=>date)));
  return <GlassCard>
    <h2 className="text-lg font-semibold">Company financial statements</h2>
    {availableSources.length > 0 && <label className="mt-4 block text-sm font-medium">Financial source & reporting basis
      <select className="mt-2 block min-h-11 w-full max-w-xl rounded-lg border px-3" style={{borderColor:"var(--border)",background:"var(--bg-primary)",color:"var(--text-primary)"}} value={sourceId} onChange={event=>setSelectedSource({symbol,id:event.target.value})}>
        <option value="">Automatic · saved official source when available</option>
        {availableSources.map(item=><option key={item.id} value={item.id}>{item.source} · {item.basis} · {item.currency}</option>)}
      </select>
      <span className="mt-1 block text-xs font-normal">Sources, accounting standards and reporting bases stay separate.</span>
    </label>}
    <p className="mt-1 text-sm">{current ? `${current.source} · retrieved ${displayResearchDate(current.retrieved_at)} · ${currency ?? "Currency not supplied"} · ${currency === "INR" ? "amounts in ₹ Cr" : "amounts in reporting currency"}` : error ?? "Loading saved statements…"}</p>
    {current && ["NSE","BSE"].some(exchange=>current.source.startsWith(`${exchange} official structured · `)) && <p className="mt-2 text-xs leading-5" style={{color:"var(--text-secondary)"}}>Reported XBRL facts mapped with identity, context and unit checks. Missing facts remain blank. EPS split/bonus comparability and share-count verification remain separate; download success does not approve a score.</p>}
    <p className="mt-2 text-xs" style={{color:"var(--text-secondary)"}}>{current?.basis ?? "Reported periods stay separate from estimates. Missing statements are not filled with zeros."}</p>
    {withheldPeriods.size > 0 && <p role="status" className="mt-3 rounded-lg border p-3 text-sm" style={{borderColor:"var(--border)",color:"var(--text-secondary)"}}>Profit attribution needs review in {withheldPeriods.size} reported periods. Conflicting profit and EPS figures are left blank and excluded from calculations; other supported figures remain available.</p>}
    {current && <FinancialHealthPanel key={`${symbol}:${sourceId}:${current.retrieved_at}`} symbol={symbol} sourceId={sourceId || undefined}/>}
    {current && current.source !== "Yahoo Finance" && <FinancialSourceComparison key={`${current.symbol}:${current.source_id}`} data={current} />}
    {evidence.length > 0 && <details className="mt-3"><summary className="min-h-11 cursor-pointer text-sm font-semibold">Source documents · {evidence.length} reports</summary><ul className="space-y-2 text-sm">{evidence.map(item=><li key={item.source_url}><a href={item.source_url.startsWith("https://") ? item.source_url : undefined} target="_blank" rel="noreferrer" className="underline">Open source report</a> · {item.accounting_standard ?? "Accounting standard not recorded"}{item.reported_on ? ` · approval/disclosure dated ${displayResearchDate(item.reported_on)}` : ""}</li>)}</ul></details>}
    {current?.history_coverage && <details className="mt-4 rounded-lg border p-4" style={{borderColor:"var(--border)"}}>
      <summary className="cursor-pointer text-sm font-semibold">Saved financial history · {current.history_coverage.status === "COMPLETE" ? "Five-year target covered" : "History incomplete — view coverage"}</summary>
      <p className="mt-2 text-xs">{current.storage}</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">{Object.entries(current.history_coverage.streams).map(([key,stream])=><div key={key} className="rounded-lg border p-3 text-sm" style={{borderColor:"var(--border)"}}>
        <p className="font-semibold capitalize">{key.replaceAll("_"," ")}: {stream.observed_periods}{stream.target_periods ? ` / ${stream.target_periods} target periods` : " observed periods"}</p>
        <p className="mt-1 text-xs">Latest: {stream.latest_period ? displayResearchDate(stream.latest_period) : "Unavailable"}</p>
        {!!stream.missing_periods.length && <p className="mt-1 text-xs">Missing targets: {stream.missing_periods.map(displayResearchDate).join(", ")}</p>}
        {!!stream.incomplete_metrics.length && <p className="mt-1 text-xs">{stream.incomplete_metrics.length} periods have missing key metrics.</p>}
      </div>)}</div>
      <p className="mt-3 text-xs">{current.history_coverage.note}</p>
    </details>}
    <div className="mt-5 flex flex-wrap gap-4">
      <div role="group" aria-label="Financial reporting frequency" className="flex flex-wrap gap-2">{[["annual","Annual"],["quarterly","Quarterly"],["cumulative","Cumulative YTD"]].map(([value,label])=><button key={value} type="button" aria-pressed={period===value} onClick={()=>{setPeriod(value);if(value==="cumulative"&&kind==="balance")setKind("income");}} className="min-h-11 rounded-lg border px-3 text-sm" style={{borderColor:"var(--border)",color:period===value?"var(--accent-up-text)":"var(--text-primary)"}}>{label}</button>)}</div>
      <div role="group" aria-label="Statement type" className="flex flex-wrap gap-2">{[["income","Profit & loss"],["balance","Balance sheet"],["cash","Cash flow"]].filter(([value])=>period!=="cumulative"||value!=="balance").map(([value,label])=><button key={value} type="button" aria-pressed={kind===value} onClick={()=>setKind(value)} className="min-h-11 rounded-lg border px-3 text-sm" style={{borderColor:"var(--border)",color:kind===value?"var(--accent-up-text)":"var(--text-primary)"}}>{label}</button>)}</div>
    </div>
    {statement?.status === "READY" ? <>
      <div className="mt-5 overflow-x-auto"><table className="w-full min-w-[500px] text-sm"><caption className="mb-3 text-left">{period === "annual" ? "Annual" : period === "cumulative" ? "Cumulative YTD — separate from discrete quarters" : "Quarterly"} reporting periods · {currency === "INR" ? "Amounts in ₹ crore (Cr) · EPS ₹/share · shares, percentages & ratios use their own units" : "Amounts in reporting currency · EPS per share · counts & ratios use their own units"}</caption><thead><tr><th className="p-3 text-left">Metric</th>{statement.periods.map(date=><th className="p-3 text-right font-medium" key={date}>{displayResearchDate(date)}{statement.period_metadata?.[date]?.start_date && <small className="mt-1 block font-normal">From {displayResearchDate(statement.period_metadata[date].start_date!)}</small>}</th>)}</tr></thead><tbody>{displayed.map(row=><tr key={row.label} className="border-t" style={{borderColor:"var(--border)"}}><th className="p-3 text-left font-medium">{row.label}</th>{row.values.map((value,i)=><td key={i} title={financialExactValue(value,row.label,currency,row.unit)} className="whitespace-nowrap p-3 text-right tabular-nums">{formatFinancialValue(value,row.label,currency,row.unit)}</td>)}</tr>)}</tbody></table></div>
      <button type="button" className="mt-3 min-h-11 text-sm font-semibold" style={{color:"var(--accent-up-text)"}} onClick={()=>setAllRows(!allRows)}>{allRows ? "Show key metrics" : `Show all ${rows.length} statement rows`}</button>
    </> : <p role="status" className="mt-5 text-sm">{statement?.reason ?? current?.reason ?? error ?? "Statement data is loading. Other Research sections remain usable."}</p>}
  </GlassCard>;
}
