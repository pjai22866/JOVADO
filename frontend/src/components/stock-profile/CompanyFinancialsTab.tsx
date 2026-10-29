"use client";
import { useEffect, useState } from "react";
import { getCompanyFinancials, type CompanyFinancials } from "@/lib/api";
import { displayResearchDate } from "@/lib/research-snapshot";
import { GlassCard } from "@/components/ui/GlassCard";

export function CompanyFinancialsTab({ symbol }: { symbol: string }) {
  const [data, setData] = useState<CompanyFinancials | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [period, setPeriod] = useState("annual");
  const [kind, setKind] = useState("income");
  const [allRows, setAllRows] = useState(false);
  useEffect(()=>{let active=true;getCompanyFinancials(symbol).then(value=>{if(active)setData(value);}).catch(()=>{if(active)setError("Financial statements could not be loaded. Try reopening this section.");});return()=>{active=false;};},[symbol]);
  const current = data?.symbol === symbol ? data : null;
  const statement = current?.statements[`${period}_${kind}`];
  const currency = current?.currency;
  const rows = statement?.rows ?? [];
  const mainLabels = kind === "income" ? ["Total Revenue", "Operating Income", "Net Income", "Diluted EPS"] : kind === "balance" ? ["Total Assets", "Total Liabilities Net Minority Interest", "Stockholders Equity", "Total Debt", "Cash And Cash Equivalents"] : ["Operating Cash Flow", "Investing Cash Flow", "Financing Cash Flow", "Free Cash Flow"];
  const highlights = rows.filter(row=>mainLabels.includes(row.label));
  const displayed = allRows || !highlights.length ? rows : highlights;
  const format = (value: number | null) => value == null ? "—" : value.toLocaleString("en-IN",{maximumFractionDigits:2});
  return <GlassCard>
    <h2 className="text-lg font-semibold">Company financial statements</h2>
    <p className="mt-1 text-sm">{current ? `${current.source} · retrieved ${displayResearchDate(current.retrieved_at)} · ${currency ?? "Currency not supplied"} · original provider units` : error ?? "Loading provider statements…"}</p>
    <p className="mt-2 text-xs" style={{color:"var(--text-secondary)"}}>{current?.basis ?? "Reported periods stay separate from estimates. Missing statements are not filled with zeros."}</p>
    <div className="mt-5 flex flex-wrap gap-4">
      <div role="group" aria-label="Financial reporting frequency" className="flex gap-2">{["annual","quarterly"].map(v=><button key={v} type="button" aria-pressed={period===v} onClick={()=>setPeriod(v)} className="min-h-11 rounded-lg border px-3 text-sm capitalize" style={{borderColor:"var(--border)",color:period===v?"var(--accent-up-text)":"var(--text-primary)"}}>{v}</button>)}</div>
      <div role="group" aria-label="Statement type" className="flex flex-wrap gap-2">{[["income","Profit & loss"],["balance","Balance sheet"],["cash","Cash flow"]].map(([value,label])=><button key={value} type="button" aria-pressed={kind===value} onClick={()=>setKind(value)} className="min-h-11 rounded-lg border px-3 text-sm" style={{borderColor:"var(--border)",color:kind===value?"var(--accent-up-text)":"var(--text-primary)"}}>{label}</button>)}</div>
    </div>
    {statement?.status === "READY" ? <>
      <div className="mt-5 overflow-x-auto"><table className="w-full min-w-[500px] text-sm"><caption className="mb-3 text-left">{period === "annual" ? "Annual" : "Quarterly"} reporting periods · {"Original units; EPS per share; share counts and ratios retain source units"}</caption><thead><tr><th className="p-3 text-left">Metric</th>{statement.periods.map(date=><th className="p-3 text-right font-medium" key={date}>{displayResearchDate(date)}</th>)}</tr></thead><tbody>{displayed.map(row=><tr key={row.label} className="border-t" style={{borderColor:"var(--border)"}}><th className="p-3 text-left font-medium">{row.label}</th>{row.values.map((value,i)=><td key={i} className="p-3 text-right tabular-nums">{format(value)}</td>)}</tr>)}</tbody></table></div>
      <button type="button" className="mt-3 min-h-11 text-sm font-semibold" style={{color:"var(--accent-up-text)"}} onClick={()=>setAllRows(!allRows)}>{allRows ? "Show key metrics" : `Show all ${rows.length} statement rows`}</button>
    </> : <p role="status" className="mt-5 text-sm">{statement?.reason ?? current?.reason ?? error ?? "Statement data is loading. Other Research sections remain usable."}</p>}
  </GlassCard>;
}
