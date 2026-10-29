"use client";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getGcdCycleReport, getCorpActionPeers, getCorpActionAnnouncements } from "@/lib/api";
import { researchTimeframeRows } from "@/lib/research-chart-layout";
import { displayResearchDate } from "@/lib/research-snapshot";
import type { CanonicalResearchReport } from "@/types/research-v2";
import type { DeliveryInfo, MarketParticipation, OiSummary } from "@/types/stock-profile";
import type { TabLabel } from "./SubTabs";

export function useResearchData<T>(symbol: string, load: (symbol: string) => Promise<T>) {
  const [result,setResult] = useState<{symbol:string;data:T|null;error:string|null}>({symbol:"",data:null,error:null});
  const [retry,setRetry] = useState(0);
  useEffect(()=>{let active=true;load(symbol).then(data=>{if(active)setResult({symbol,data,error:null});}).catch(cause=>{if(active)setResult({symbol,data:null,error:cause instanceof ApiError ? cause.message : "This source could not be loaded."});});return()=>{active=false;};},[symbol,load,retry]);
  return {data:result.symbol===symbol?result.data:null,error:result.symbol===symbol?result.error:null,retry:()=>setRetry(v=>v+1)};
}
const pct = (v: number | string | null | undefined) => v == null ? "Unavailable" : `${Number(v)>=0?"+":""}${Number(v).toFixed(2)}%`;
const human = (s: string | null | undefined) => s ? s.toLowerCase().replaceAll("_"," ") : "Unavailable";
const actionStyle = {color:"var(--accent-up-text)"};
function Panel({title,children,action,onOpen}:{title:string;children:ReactNode;action:string;onOpen:()=>void}) {
  return <GlassCard className="flex h-full flex-col"><h2 className="text-lg font-semibold">{title}</h2><div className="mt-3 flex-1 space-y-2 text-sm">{children}</div><button type="button" onClick={onOpen} className="mt-4 min-h-11 border-t pt-3 text-left text-sm font-semibold" style={{...actionStyle,borderColor:"var(--border)"}}>{action} →</button></GlassCard>;
}
function Line({label,value}:{label:string;value:string}) {return <div className="flex flex-wrap justify-between gap-2 border-b py-2 text-sm" style={{borderColor:"var(--border)"}}><span>{label}</span><strong className="font-medium capitalize">{value}</strong></div>;}

export function ResearchEvidence({symbol,report,participation,loading,error,onOpen}:{symbol:string;report?:CanonicalResearchReport;participation:MarketParticipation|null;loading:boolean;error:string|null;onOpen:(tab:TabLabel)=>void}) {
  const rows = researchTimeframeRows(report);
  const trendStyle = (state: string | null) => {
    const color = state?.includes("BEAR") ? "var(--down-text)" : state?.includes("BULL") ? "var(--accent-up-text)" : state?.includes("TRANSITION") ? "var(--warning-text)" : "var(--text-primary)";
    return { color, backgroundColor: "color-mix(in srgb, " + color + " 12%, var(--surface))" };
  };
  return <GlassCard className="flex h-full flex-col">
    <h2 className="text-lg font-semibold">Technical snapshot</h2>
    <p className="mt-1 text-xs">Confirmed candles · {displayResearchDate(report?.exchange_session_date)}</p>
    <table className="mt-3 w-full table-fixed text-left text-xs">
      <caption className="sr-only">Monthly, weekly, daily, hourly and 15-minute trend, health and RSI</caption>
      <thead><tr className="border-b" style={{borderColor:"var(--border)"}}><th scope="col" className="w-[13%] py-2 font-medium">TF</th><th scope="col" className="w-[32%] py-2 font-medium">Trend</th><th scope="col" className="w-[34%] py-2 font-medium">Health</th><th scope="col" className="w-[21%] py-2 text-right font-medium">RSI 14</th></tr></thead>
      <tbody>{rows.map(row=><tr key={row.frame} className="border-b" style={{borderColor:"var(--border)"}}><th scope="row" className="py-3 pr-1 font-semibold">{row.label}</th><td className="py-3 pr-2"><span className="inline-block max-w-full rounded-md px-1.5 py-1 capitalize" style={trendStyle(row.trend)}>{human(row.trend)}</span></td><td className="py-3 pr-2 capitalize">{human(row.health)}</td><td className="py-3 text-right tabular-nums">{row.rsi==null?"—":row.rsi.toFixed(1)}</td></tr>)}</tbody>
    </table>
    <h3 className="mt-5 text-xs font-semibold uppercase tracking-wider">Participation evidence</h3>
    <Line label="Delivery" value={loading?"Loading…":participation?.status==="READY"?human(participation.delivery.trend):"Unavailable"}/>
    <Line label="OBV" value={loading?"Loading…":participation?.status==="READY"?human(participation.obv.trend):"Unavailable"}/>
    <Line label="Volume vs own 20D" value={participation?.volume.vs_own_20d==null?"Unavailable":`${participation.volume.vs_own_20d.toFixed(2)}×`}/>
    <p className="mt-3 text-xs">Flow data through {displayResearchDate(participation?.data_as_of)}</p>
    {error&&<p role="status" className="mt-2 text-xs" style={{color:"var(--warning-text)"}}>{error}</p>}
    <div className="mt-auto pt-3">
      <details className="border-t pt-2 text-xs" style={{borderColor:"var(--border)"}}><summary className="min-h-11 py-2" style={actionStyle}>Candle dates & how to read Health</summary><p className="leading-5">Health describes the condition of the displayed trend. A healthy bearish trend remains bearish; it is not a bullish signal.</p>{rows.map(row=><p className="mt-2 leading-5" key={row.frame}>{row.label}: {row.confirmedThrough ? `${displayResearchDate(row.confirmedThrough)}${row.confirmedThrough.includes("T") ? ` · ${new Date(row.confirmedThrough).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata"})} IST` : ""}` : "No confirmed candle"}{row.reason ? ` · ${row.reason}` : ""}</p>)}</details>
      <button type="button" onClick={()=>onOpen("Delivery")} className="min-h-11 text-left text-sm font-semibold" style={actionStyle}>Inspect participation evidence →</button>
      <Link href={`/trend-analyzer?symbol=${encodeURIComponent(symbol)}`} className="flex min-h-11 items-center text-sm" style={actionStyle}>Full Technical Analyzer →</Link>
    </div>
  </GlassCard>;
}

export function ResearchCockpitCards({symbol,report,participation,delivery,oiSummary,onOpen}:{symbol:string;report?:CanonicalResearchReport;participation:MarketParticipation|null;delivery:DeliveryInfo;oiSummary:OiSummary;onOpen:(tab:TabLabel)=>void}) {
  const gcd=useResearchData(symbol,getGcdCycleReport);
  const peers=useResearchData(symbol,getCorpActionPeers);
  const news=useResearchData(symbol,getCorpActionAnnouncements);
  const cycle=gcd.data?.selected_cycle;
  const month=Number(report?.exchange_session_date.slice(5,7) ?? 1);
  const profiles=report?.reports.seasonality?.profiles ?? [];
  const fno=report?.reports.fno_context;
  const issue=(error:string|null,retry:()=>void)=><p role="status">{error??"Loading…"}{error&&<button type="button" className="ml-2 min-h-11 underline" onClick={retry}>Retry</button>}</p>;
  return <div className="space-y-5">
    <div className="grid items-stretch gap-5 lg:grid-cols-3">
      <Panel title="Delivery & participation" action="Full Delivery & OBV history" onOpen={()=>onOpen("Delivery")}>
        <Line label="Latest / 20D delivery" value={`${delivery.today_pct==null?"—":delivery.today_pct.toFixed(1)+"%"} / ${delivery.avg_20d==null?"—":delivery.avg_20d.toFixed(1)+"%"}`}/>
        <Line label="OBV" value={human(participation?.obv.trend)}/>
        <p>{participation?.signal.note??delivery.reason??"Participation requires matching price, delivery and volume observations."}</p>
        <p className="text-xs">Data through {displayResearchDate(delivery.data_through)}</p>
      </Panel>
      <Panel title="Seasonality · three-month view" action="Full month history & progress" onOpen={()=>onOpen("Seasonality")}>
        {[0,1,2].map(offset=>{const m=(month-1+offset)%12+1;const p=profiles.find(p=>p.month===m);return <div key={m} className="border-b py-2" style={{borderColor:"var(--border)"}}><div className="flex justify-between gap-2"><span>{offset===0?"Report month":offset===1?"Next month":"Next +2"} · {p?.month_name??new Date(2026,m-1,1).toLocaleString("en-IN",{month:"short"})}</span><strong>{p?.mean_return_pct!=null?pct(p.mean_return_pct):"Unavailable"}</strong></div>{p&&<p className="mt-1 text-xs">Median {pct(p.median_return_pct)} · {p.positive_frequency_pct==null?"—":Number(p.positive_frequency_pct).toFixed(0)+"%"} positive · {p.sample_size} samples · {human(p.sample_tier)}</p>}</div>;})}
        <p className="text-xs">Historical averages are descriptive; insufficient samples are not a confirmed edge. Report as of {displayResearchDate(report?.exchange_session_date)}. Current progress remains separate.</p>
      </Panel>
      <Panel title="F&O positioning" action="Expiry, options & OI history" onOpen={()=>onOpen("F&O data")}>
        <Line label="Eligibility" value={human(fno?.eligibility??oiSummary.eligibility)}/>
        <p>{oiSummary.verdict?.headline??fno?.reason??oiSummary.reason??"No verified derivatives observation available."}</p>
        <p>{oiSummary.verdict?.summary}</p>
        <p className="text-xs">Same-contract evidence · {displayResearchDate(fno?.futures.confirmed_date)}</p>
      </Panel>
    </div>
    <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
      <Panel title="GCD · historical cycle window" action="Cycle calendar, validation & outcomes" onOpen={()=>onOpen("GCD")}>
        {cycle&&gcd.data ? <><Line label={`${human(cycle.direction)} · ${human(cycle.state)}`} value={displayResearchDate(cycle.anchor_date)}/><div className="grid grid-cols-2 gap-3 sm:grid-cols-4"><div><small>Window</small><p>{cycle.window_sessions} sessions</p></div><div><small>Historical win rate</small><p>{cycle.win_rate_pct.toFixed(0)}% · {cycle.sample_years}Y</p></div><div><small>Median intended move</small><p>{pct(cycle.median_return_pct)}</p></div><div><small>Held-out validation</small><p>{human(cycle.validation?.status)}</p></div></div><p>{gcd.data.seasonality_confirmation.summary}</p><p className="text-xs">GCD data through {displayResearchDate(gcd.data.data_as_of)}. Historical evidence does not replace current confirmation.</p></> : issue(gcd.error,gcd.retry)}
      </Panel>
      <Panel title="Company & financials" action="Annual / quarterly statements" onOpen={()=>onOpen("Financials")}>
        <p>Profit & loss, balance sheet and cash-flow history in their reported currency and periods.</p><p className="text-xs">Loaded on demand. Valuation, ownership history and source details remain in the stock snapshot above.</p>
      </Panel>
    </div>
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel title="Industry peers" action="Full peer comparison" onOpen={()=>onOpen("Peers")}>
        {peers.data ? <><p className="text-xs">{peers.data.industry??"Industry unavailable"} · {displayResearchDate(peers.data.data_as_of)} · 1M returns</p>{peers.data.peers.slice(0,3).map(p=><div key={p.symbol} className="flex justify-between gap-3 py-2"><Link href={`/research/stock-profile/${encodeURIComponent(p.symbol)}`} style={actionStyle}>{p.symbol} →</Link><span>{pct(p.return_1m)}</span></div>)}{!peers.data.peers.length&&<p>No comparable industry peers returned.</p>}</> : issue(peers.error,peers.retry)}
      </Panel>
      <Panel title="What changed?" action="News, filings & company events" onOpen={()=>onOpen("News")}>
        {news.data ? <>{news.data.items.slice(0,2).map((item,i)=><div key={`${item.datetime}-${i}`} className="border-b py-2" style={{borderColor:"var(--border)"}}><p className="text-xs">{item.source==="NSE"?"NSE filing":"Media"} · {displayResearchDate(item.date)}</p><p>{item.source==="NSE"?item.summary:item.headline}</p></div>)}{!news.data.items.length&&<p>No recent updates returned. This is not confirmation that no event exists.</p>}<button type="button" className="min-h-11 text-xs underline" onClick={()=>onOpen("Corp action")}>Dividend & split history</button></> : issue(news.error,news.retry)}
      </Panel>
    </div>
  </div>;
}
