"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { feedHealth, type HomeQuote } from "@/lib/home-health";
import { usableHomeLive, type HomeLive, type FnoLive } from "@/lib/home-live";
import s from "../TwinPulseHome.module.css";

type Snapshot = { checked_at?: string; cache_status: string; global?: HomeQuote[]; futures?: HomeQuote[]; commodities?: HomeQuote[]; volatility?: HomeQuote[]; issues?: string[]; news?: { issues?: string[]; scope?: string } };
type FuturesSnapshot = FnoLive & { covered?: number; universe?: number; excluded?: number; acquisition_seconds?: number };
const time = (v?: string) => v && Number.isFinite(Date.parse(v)) ? new Date(v).toLocaleString("en-IN", {timeZone:"Asia/Kolkata",dateStyle:"medium",timeStyle:"short"})+" IST" : "Not supplied";
const count = (v?: number) => Number.isInteger(v) && (v ?? -1) >= 0 ? v?.toLocaleString("en-IN") : "—";

/** All technical card detail stays available here, instead of repeating on Home. */
export function HomeFeedHealth() {
  const [data,setData] = useState<Snapshot|null>(null);
  const [failed,setFailed] = useState(false);
  const [current,setCurrent] = useState<HomeLive|null>(null);
  const [currentFailed,setCurrentFailed] = useState(false);
  const [futures,setFutures] = useState<FuturesSnapshot|null>(null);
  const [futuresFailed,setFuturesFailed] = useState(false);
  useEffect(()=>{
    let reading=false,disposed=false;
    let controller: AbortController|null=null;
    const read = async () => {
      if(reading || document.hidden)return;
      reading=true;
      const request=new AbortController();
      controller=request;
      const timeout=setTimeout(()=>request.abort(),20000);
      try {
        const [market,cash,fno]=await Promise.allSettled([
          apiFetch<Snapshot>("/api/home/markets",{signal:request.signal}),
          apiFetch<HomeLive>("/api/home/live",{signal:request.signal}),
          apiFetch<FuturesSnapshot>("/api/home/fno-live",{signal:request.signal}),
        ]);
        if(disposed)return;
        if(market.status==="fulfilled"){setData(market.value);setFailed(false);}else setFailed(true);
        if(cash.status==="fulfilled"){setCurrent(cash.value);setCurrentFailed(false);}else setCurrentFailed(true);
        if(fno.status==="fulfilled"){setFutures(fno.value);setFuturesFailed(false);}else setFuturesFailed(true);
      } finally {
        clearTimeout(timeout);
        reading=false;
      }
    };
    void read();
    const timer=setInterval(()=>void read(),30000);
    return ()=>{disposed=true;controller?.abort();clearInterval(timer);};
  },[]);
  const cashReady=usableHomeLive(current,currentFailed);
  const fnoReady=usableHomeLive(futures,futuresFailed);
  const acquisition=(snapshot:HomeLive|FuturesSnapshot|null,refreshFailed:boolean,ready:boolean) =>
    refreshFailed ? "Refresh failed — retained observations need review" : !snapshot ? "Loading" :
      snapshot.is_market_open===false ? "Session closed" : ready ? snapshot.status==="PARTIAL" ? "Updated · partial coverage" : "Updated" : snapshot.cache_status==="WARMING" ? "Updating" : "Current data unavailable";
  const groups: { label:string; rows:HomeQuote[]|undefined; failed:boolean; ineligible?:boolean }[]=[
    {label:"India · current-session indices",rows:current?.indices,failed:currentFailed,ineligible:!cashReady},
    ...([['World markets','global'],['US futures','futures'],['Commodities & currencies','commodities'],['US volatility','volatility']] as const)
      .map(([label,key])=>({label,rows:data?.[key],failed})),
  ];
  return <section id="market-feeds" className={s.home} aria-label="Home market feed health" style={{scrollMarginTop:100}}>
    <h1>Home market feeds</h1>
    <p className={s.meta}>Green: updated observation / latest expected close · Yellow: updating, delayed or review · Red: missing. These describe data health, not price direction or a LIVE guarantee.</p>
    <div className={s.memberGrid}>
      <section className={s.member} aria-label="Current cash acquisition status"><h2>India · Home current data</h2>
        <p>{acquisition(current,currentFailed,cashReady)}</p>
        <p>Cache: {current?.cache_status || "Loading"} · Acquisition: {time(current?.checked_at)}</p>
        <p>Latest quote: {time(current?.as_of)} · Oldest included quote: {time(current?.oldest_quote_at)}</p>
        <p>Cash quote coverage: {count(current?.covered)} / {count(current?.universe)} stored stocks · Excluded: {count(current?.excluded)}</p>
        <p>Indices with quotes: {count(current?.indices?.filter(row=>row.status==="SNAPSHOT").length)} / {count(current?.indices?.length)}</p>
        <p>Source: Upstox cash quotes · Acquisition interval: {current?.acquisition_seconds || 15}s · Cache validity: 45s</p>
        {current?.reason && <p>{current.reason}</p>}
        <p>{current?.scope || "Mapped stored cash universe; missing, old and invalid quotes are excluded. No completed-session fallback."}</p>
      </section>
      <section className={s.member} aria-label="Current futures acquisition status"><h2>F&O · Home current data</h2>
        <p>{acquisition(futures,futuresFailed,fnoReady)}</p>
        <p>Cache: {futures?.cache_status || "Loading"} · Acquisition: {time(futures?.checked_at)}</p>
        <p>Latest quote: {time(futures?.as_of)}</p>
        <p>Futures quote coverage: {count(futures?.covered)} / {count(futures?.universe)} stored contracts · Excluded: {count(futures?.excluded)}</p>
        <p>Daily classifications verified: {count(futures?.classification_covered)} · Unverified references: {count(futures?.classification_unverified)}</p>
        <p>Source: Upstox stock-futures quotes · Acquisition interval: {futures?.acquisition_seconds || 15}s · Cache validity: 45s</p>
        {futures?.reason && <p>{futures.reason}</p>}
        <p>{futures?.scope || "Current named contracts only; price/OI needs a matching prior-session contract reference. No completed-session fallback."}</p>
      </section>
    </div>
    {(currentFailed || futuresFailed) && <p role="alert" className={s.warning}>Current Home feed status could not be refreshed. Retained coverage and timestamps describe the previous response.</p>}
    <p className={s.meta}>Global / commodity acquisition: {time(data?.checked_at)} · Cache: {data?.cache_status || "Loading"}. Acquisition time is not quote time. Delayed feed status does not mean its exchange is closed. Rolling futures are not dated exchange contracts. Mini charts show available daily history, not intraday ticks. This page checks feed health every 30s while visible.</p>
    {failed && <p role="alert" className={s.warning}>Feed status could not be refreshed. Any retained observations need review.</p>}
    {groups.map(({label,rows,failed:groupFailed,ineligible})=><section key={label}>
      <h2>{label}</h2>{!rows?.length && <p className={s.meta}>No observations supplied for this feed.</p>}<div className={s.memberGrid}>{rows?.map(row=>{
        const h=ineligible && !groupFailed && row.price!==null ? {colour:"YELLOW",label:"Review",detail:"Current-session acquisition is not eligible. Retained quote times are shown for review; Home does not use these as current data."} : feedHealth(row,groupFailed);
        return <details className={s.member} key={row.name}><summary style={{cursor:"pointer",minHeight:44}}><span className={`${s.healthDot} ${s[`health${h.colour}`]}`} aria-hidden="true" /> {row.name} · {h.label}</summary>
          <p>{h.detail}</p><p>Quote: {row.price ?? "Missing"} {row.unit} · Move: {row.change_pct ?? "—"}%</p>
          <p>Quote as of: {time(row.as_of)} · Provider state: {row.status}</p>
          <p>Source: {row.provider || "Not supplied"} · Contract: {row.contract || "Provider index / spot series"}</p>
          {row.reason && <p>{row.reason}</p>}
          {row.day_low !== undefined && <p>Day range: {row.day_low} – {row.day_high}</p>}
          <p>Chart: {row.history_provider || (row.series?.length ? row.provider : "Daily history not supplied")} · {row.history_status || "No additional history status"} · As of {time(row.history_as_of)}</p>
          {row.reference_check && <p>Independent reference: {row.reference_check.status} · {row.reference_check.date} · USDINR {row.reference_check.usdinr} · Difference {row.reference_check.difference_pct}% · {row.reference_check.scope}</p>}
        </details>;
      })}</div></section>)}
    <details className={s.source}><summary>Feed coverage & acquisition issues</summary>{[...(data?.issues || []),...(data?.news?.issues || [])].map((v,i)=><p key={i}>{v}</p>)}<p>{data?.news?.scope}</p></details>
  </section>;
}
