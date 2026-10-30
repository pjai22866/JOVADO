"use client";
import { useEffect, useState } from "react";
import { apiFetch, type FinancialCoverage } from "@/lib/api";
import { GlassCard } from "@/components/ui/GlassCard";

type Status = {
  report_documents?: number; stocks_with_statements?: number; states: Record<string, number>;
  captures: number; statement_versions: number; note: string; checked_at?: string;
  collection?: {status:string;worker_active:boolean;last_attempt:string|null;due:number;total:number;queued:number;note:string};
  official_downloads?: {status:string;updated_at?:string;states:Record<string,number>;symbols:string[];note:string};
  samples: Array<{symbol:string;state:string;last_success:string|null;reason:string|null;coverage:FinancialCoverage}>;
};
const dateLabel = (value?:string|null) => value ? new Date(value).toLocaleString("en-IN",{timeZone:"Asia/Kolkata",dateStyle:"medium",timeStyle:"short"})+" IST" : "Not yet recorded";

export function FinancialHistoryHealth() {
  const [data,setData] = useState<Status|null>(null);
  const [failed,setFailed] = useState(false);
  useEffect(()=>{
    let disposed=false,busy=false;
    const controller=new AbortController();
    const read=async()=>{
      if(busy||document.hidden)return;
      busy=true;
      try {
        const value=await apiFetch<Status>("/api/research/stock-profile/financial-history/status", {
          signal:AbortSignal.any([controller.signal,AbortSignal.timeout(20000)]),
        });
        if(!disposed){setData(value);setFailed(false);}
      } catch {if(!disposed)setFailed(true);}
      finally {busy=false;}
    };
    void read();
    const timer=setInterval(()=>void read(),30000);
    const visible=()=>{if(!document.hidden)void read();};
    document.addEventListener("visibilitychange",visible);
    return()=>{disposed=true;controller.abort();clearInterval(timer);document.removeEventListener("visibilitychange",visible);};
  },[]);
  const collection=data?.collection;
  const official=data?.official_downloads;
  return <section className="mx-auto mt-6 max-w-[1600px] px-4 pb-8" aria-label="Financial history coverage"><GlassCard>
    <h2 className="text-lg font-semibold">Financial history · download coverage</h2>
    <p role="status" className="mt-2 text-sm">{failed ? "Coverage refresh failed. Any retained counts below are from the last successful check." : !data ? "Loading saved coverage…" : `${data.captures.toLocaleString("en-IN")} source captures · ${data.statement_versions.toLocaleString("en-IN")} statement versions · ${data.stocks_with_statements ?? 0} stocks with values · ${data.report_documents ?? 0} report PDFs saved`}</p>
    {data && <>
      <p className="mt-2 text-xs" style={{color:"var(--text-secondary)"}}>Checked {dateLabel(data.checked_at)} · Updates every 30 seconds while visible</p>
      {collection && <div className="mt-4 rounded-xl border p-4" style={{borderColor:"var(--border)"}}>
        <h3 className="font-semibold">Provider collection · {collection.status.replaceAll("_"," ")}</h3>
        <p className="mt-2 text-sm">{collection.note}</p>
        <p className="mt-2 text-sm">{collection.queued.toLocaleString("en-IN")} queued of {collection.total.toLocaleString("en-IN")} tracked stocks · {collection.due.toLocaleString("en-IN")} attempts due</p>
        <p className="mt-2 text-xs" style={{color:"var(--text-secondary)"}}>Latest attempt {dateLabel(collection.last_attempt)}. A saved partial history is not a complete five-year dataset.</p>
      </div>}
      <div className="mt-4 flex flex-wrap gap-3">{Object.entries(data.states).map(([state,count])=><span className="rounded-lg border px-3 py-2 text-sm" style={{borderColor:"var(--border)"}} key={state}>{state}: <strong>{count.toLocaleString("en-IN")}</strong></span>)}</div>
      <p className="mt-3 text-sm">{data.note}</p>
      {official && <div className="mt-4 rounded-xl border p-4" style={{borderColor:"var(--border)"}}>
        <h3 className="font-semibold">Official issuer documents · separate pilot</h3>
        <p className="mt-2 text-sm">{official.symbols.join(", ") || "No registered ledger available"}</p>
        <div className="mt-3 flex flex-wrap gap-3">{Object.entries(official.states).map(([state,count])=><span key={state} className="text-sm">{state}: <strong>{count}</strong></span>)}</div>
        <p className="mt-2 text-sm">{official.note}</p>
        <p className="mt-2 text-xs" style={{color:"var(--text-secondary)"}}>Ledger updated {dateLabel(official.updated_at)}</p>
      </div>}
      <details className="mt-4"><summary className="min-h-11 cursor-pointer text-sm font-semibold">Latest collection attempts & missing history</summary>
        <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr><th className="p-3 text-left">Stock</th><th className="p-3 text-left">History</th><th className="p-3 text-left">Annual income / quarterly income</th><th className="p-3 text-left">Last saved</th></tr></thead><tbody>{data.samples.map(row=><tr key={row.symbol} className="border-t" style={{borderColor:"var(--border)"}}><td className="p-3"><a className="underline" href={`/research/stock-profile/${encodeURIComponent(row.symbol)}?tab=Financials`}>{row.symbol}</a></td><td className="p-3">{row.state}{row.reason && <p className="mt-1 text-xs">{row.reason}</p>}</td><td className="p-3">{row.coverage.streams?.annual_income?.observed_periods ?? 0} / {row.coverage.streams?.quarterly_income?.observed_periods ?? 0}</td><td className="p-3">{dateLabel(row.last_success)}</td></tr>)}</tbody></table></div>
      </details>
    </>}
  </GlassCard></section>;
}
