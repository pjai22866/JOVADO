"use client";
import { useState } from "react";
import { getCompanyFinancials, getFinancialSources, type CompanyFinancials } from "@/lib/api";
import { compareFinancialSources } from "@/lib/research-card-metrics";
import { formatFinancialValue, financialExactValue } from "@/lib/financial-format";
import { displayResearchDate } from "@/lib/research-snapshot";

export function FinancialSourceComparison({data}:{data:CompanyFinancials}) {
  const [reference,setReference]=useState<CompanyFinancials|null>(null);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState(false);
  const result=reference ? compareFinancialSources(data,reference) : null;
  async function read() {
    if(loading||reference)return;
    setLoading(true);setError(false);
    try{
      const sources=await getFinancialSources(data.symbol);
      const provider=sources.sources.find(item=>item.source==="Yahoo Finance"&&item.currency===data.currency) || sources.sources.find(item=>item.source==="Yahoo Finance");
      if(!provider)throw new Error("No saved provider partition");
      setReference(await getCompanyFinancials(data.symbol,provider.id));
    }catch{setError(true);}finally{setLoading(false);}
  }
  return <details className="mt-3 rounded-lg border p-3" style={{borderColor:"var(--border)"}} onToggle={event=>{if(event.currentTarget.open)void read();}}>
    <summary className="min-h-11 cursor-pointer text-sm font-semibold">Compare with saved provider figures</summary>
    <p className="text-xs">{data.currency === "INR" ? "Amounts in ₹ Cr. " : ""}Compares matching metric names and reporting dates. Provider consolidation basis is unverified; differences can reflect scope, definitions or rounding and need review.</p>
    {loading && <p className="mt-2 text-sm" role="status">Loading comparison…</p>}
    {error && <button className="mt-2 min-h-11 text-sm underline" onClick={()=>void read()}>Comparison unavailable · retry</button>}
    {result && <><p className="mt-3 text-sm" role="status">{!result.currencyMatches ? "Different or missing currencies — figures are not compared." : `${result.compared} same-period figures compared · ${result.differences.length} differences`}</p>
      {!!result.differences.length && <div className="mt-3 overflow-x-auto"><table className="w-full text-sm"><thead><tr><th className="p-2 text-left">Metric / period</th><th className="p-2 text-right">Selected report</th><th className="p-2 text-right">Provider</th></tr></thead><tbody>{result.differences.map(row=><tr key={`${row.section}:${row.period}:${row.label}`} className="border-t" style={{borderColor:"var(--border)"}}><th className="p-2 text-left font-normal">{row.label}<span className="block text-xs">{row.section.replaceAll("_"," ")} · {displayResearchDate(row.period)}</span></th><td title={financialExactValue(row.selected,row.label,data.currency,row.selectedUnit)} className="whitespace-nowrap p-2 text-right tabular-nums">{formatFinancialValue(row.selected,row.label,data.currency,row.selectedUnit)}</td><td title={financialExactValue(row.reference,row.label,reference?.currency,row.referenceUnit)} className="whitespace-nowrap p-2 text-right tabular-nums">{formatFinancialValue(row.reference,row.label,reference?.currency,row.referenceUnit)}</td></tr>)}</tbody></table></div>}
      {!result.compared && result.currencyMatches && <p className="mt-2 text-sm">No matching reported metrics and periods were found.</p>}
    </>}
  </details>;
}
