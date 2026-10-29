"use client";
import { useEffect, useState } from "react";
import { apiFetch, type FinancialCoverage } from "@/lib/api";
import { GlassCard } from "@/components/ui/GlassCard";

type Status = { report_documents?: number; stocks_with_statements?: number; states: Record<string, number>; captures: number; statement_versions: number; note: string; samples: Array<{symbol: string; state: string; last_success: string | null; reason: string | null; coverage: FinancialCoverage}> };
export function FinancialHistoryHealth() {
  const [data,setData] = useState<Status|null>(null);
  const [failed,setFailed] = useState(false);
  useEffect(()=>{
    let disposed=false,busy=false;
    const controller=new AbortController();
    const read=async()=>{if(busy||document.hidden)return;busy=true;try{const value=await apiFetch<Status>("/api/research/stock-profile/financial-history/status",{signal:controller.signal});if(!disposed){setData(value);setFailed(false);}}catch{if(!disposed)setFailed(true);}finally{busy=false;}};
    void read();const timer=setInterval(()=>void read(),30000);
    return()=>{disposed=true;controller.abort();clearInterval(timer);};
  },[]);
  return <section className="mx-auto mt-6 max-w-[1600px] px-4 pb-8" aria-label="Financial history coverage"><GlassCard>
    <h2 className="text-lg font-semibold">Financial history · download coverage</h2>
    <p role="status" className="mt-2 text-sm">{failed ? "Coverage refresh unavailable. Reopen after the updated API starts." : !data ? "Loading saved coverage…" : `${data.captures.toLocaleString("en-IN")} source captures · ${data.statement_versions.toLocaleString("en-IN")} statement versions · ${data.stocks_with_statements ?? 0} stocks with values · ${data.report_documents ?? 0} report documents saved`}</p>
    {data && <><div className="mt-4 flex flex-wrap gap-3">{Object.entries(data.states).map(([state,count])=><span className="rounded-lg border px-3 py-2 text-sm" style={{borderColor:"var(--border)"}} key={state}>{state}: <strong>{count.toLocaleString("en-IN")}</strong></span>)}</div>
    <p className="mt-3 text-sm">{data.note}</p>
    <details className="mt-4"><summary className="min-h-11 cursor-pointer text-sm font-semibold">Latest collection attempts & missing history</summary>
    <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr><th className="p-3 text-left">Stock</th><th className="p-3 text-left">History</th><th className="p-3 text-left">Annual income / quarterly income</th><th className="p-3 text-left">Last saved</th></tr></thead><tbody>{data.samples.map(row=><tr key={row.symbol} className="border-t" style={{borderColor:"var(--border)"}}><td className="p-3"><a className="underline" href={`/research/stock-profile/${encodeURIComponent(row.symbol)}?tab=Financials`}>{row.symbol}</a></td><td className="p-3">{row.state}{row.reason && <p className="mt-1 text-xs">{row.reason}</p>}</td><td className="p-3">{row.coverage.streams?.annual_income?.observed_periods ?? 0} / {row.coverage.streams?.quarterly_income?.observed_periods ?? 0}</td><td className="p-3">{row.last_success ? new Date(row.last_success).toLocaleString("en-IN",{timeZone:"Asia/Kolkata",dateStyle:"medium",timeStyle:"short"})+" IST" : "Not yet saved"}</td></tr>)}</tbody></table></div></details></>}
  </GlassCard></section>;
}
