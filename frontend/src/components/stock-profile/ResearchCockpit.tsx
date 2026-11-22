"use client";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { CycleCardDetails, DeliveryCardDetails, FinancialCardDetails, FuturesCardDetails, SeasonalCardDetails } from "./ResearchCardDetails";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getGcdCycleReport, getCorpActionPeers, getCorpActionAnnouncements, getSeasonalityDetail } from "@/lib/api";
import { researchTimeframeRows } from "@/lib/research-chart-layout";
import { displayResearchDate, finite } from "@/lib/research-snapshot";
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
  const deliveryVolume = finite(participation?.delivery.regular_volume_ratio);
  const trendStyle = (state: string | null) => {
    const color = state?.includes("BEAR") ? "var(--down-text)" : state?.includes("BULL") ? "var(--accent-up-text)" : state?.includes("TRANSITION") ? "var(--warning-text)" : "var(--text-primary)";
    return { color, backgroundColor: "color-mix(in srgb, " + color + " 12%, var(--surface))" };
  };
  return <GlassCard className="flex h-full flex-col">
    <h2 className="text-lg font-semibold">Technical snapshot</h2>
    <p className="mt-1 text-xs">Last confirmed candle shown for each timeframe</p>
    <table className="mt-3 w-full table-fixed text-left text-xs">
      <caption className="sr-only">Monthly, weekly, daily, hourly and 15-minute trend, health and RSI</caption>
      <thead><tr className="border-b" style={{borderColor:"var(--border)"}}><th scope="col" className="w-[28%] py-2 font-medium">Timeframe / date</th><th scope="col" className="w-[26%] py-2 font-medium">Trend</th><th scope="col" className="w-[28%] py-2 font-medium">Health</th><th scope="col" className="w-[18%] py-2 text-right font-medium">RSI 14</th></tr></thead>
      <tbody>{rows.map(row => (
        <tr key={row.frame} className="border-b" style={{borderColor:"var(--border)"}}>
          <th scope="row" className="py-3 pr-1 font-semibold">
            {row.label}
            <span className="mt-0.5 block font-normal tabular-nums" style={{color:"var(--text-secondary)"}}>
              {displayResearchDate(row.confirmedThrough)}
            </span>
          </th>
          <td className="py-3 pr-2"><span className="inline-block max-w-full rounded-md px-1.5 py-1 capitalize" style={trendStyle(row.trend)}>{human(row.trend)}</span></td>
          <td className="py-3 pr-2 capitalize">{human(row.health)}</td>
          <td className="py-3 text-right tabular-nums">{row.rsi == null ? "—" : row.rsi.toFixed(1)}</td>
        </tr>
      ))}</tbody>
    </table>
    <h3 className="mt-5 text-xs font-semibold uppercase tracking-wider">Participation evidence</h3>
    <Line label="Delivery" value={loading?"Loading…":participation?.settlement?.regime==="T2T"?"T2T · mandatory delivery":participation?.status==="READY"?human(participation.delivery.trend):"Unavailable"}/>
    <Line label="OBV" value={loading?"Loading…":participation?.obv.status==="READY"?human(participation.obv.trend):"Unavailable"}/>
    <Line label="Traded Volume vs 20D" value={deliveryVolume == null ? "Unavailable" : `${deliveryVolume.toFixed(2)}×`}/>
    <p className="mt-3 text-xs">Volume / OBV through {displayResearchDate(participation?.price_data_as_of)}</p>
    {participation?.data_as_of !== participation?.price_data_as_of && <p className="mt-1 text-xs">Delivery last published {displayResearchDate(participation?.data_as_of)}</p>}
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
  const seasonality=useResearchData(symbol,getSeasonalityDetail);
  const fno=report?.reports.fno_context;
  const issue=(error:string|null,retry:()=>void)=><p role="status">{error??"Loading…"}{error&&<button type="button" className="ml-2 min-h-11 underline" onClick={retry}>Retry</button>}</p>;
  return <div className="space-y-5">
    <div className="grid items-stretch gap-5 lg:grid-cols-3">
      <Panel title="Delivery & participation" action="Full Delivery & OBV history" onOpen={()=>onOpen("Delivery")}>
        <DeliveryCardDetails data={participation} delivery={delivery}/>
      </Panel>
      <Panel title="Seasonality · three-month view" action="Full month history & progress" onOpen={()=>onOpen("Seasonality")}>
        {seasonality.data ? <SeasonalCardDetails data={seasonality.data} gcdYears={cycle?.sample_years}/> : issue(seasonality.error,seasonality.retry)}
      </Panel>
      <Panel title="F&O positioning" action="Expiry, options & OI history" onOpen={()=>onOpen("F&O data")}>
        <FuturesCardDetails fno={fno ?? undefined} verdict={oiSummary.verdict} trends={report?.reports.trend?.timeframes}/>
      </Panel>
    </div>
    <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
      <Panel title="GCD · historical cycle window" action="Cycle calendar, validation & outcomes" onOpen={()=>onOpen("GCD")}>
        {cycle&&gcd.data ? <CycleCardDetails data={gcd.data}/> : issue(gcd.error,gcd.retry)}
      </Panel>
      <Panel title="Company & financials" action="Annual / quarterly statements" onOpen={()=>onOpen("Financials")}>
        <FinancialCardDetails symbol={symbol}/>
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
