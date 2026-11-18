"use client";
import {useEffect,useState} from "react";
import {getFinancialHealth,type FinancialHealthReport} from "@/lib/api";
import {formatFinancialValue} from "@/lib/financial-format";
import {displayResearchDate} from "@/lib/research-snapshot";
import {IndustryNewsFeed} from "./corp-action/IndustryNewsFeed";
import {FinancialPeerEvidence} from "./FinancialPeerEvidence";

const color=(score:number|null)=>score==null?"var(--text-secondary)":score>=70?"var(--accent-up-text)":score>=40?"var(--warning-text)":"var(--down-text)";
export function FinancialHealthPanel({symbol,sourceId}:{symbol:string;sourceId?:string}) {
  const [result,setResult]=useState<{key:string;data:FinancialHealthReport|null;failed:boolean}|null>(null);
  const [retry,setRetry]=useState(0);
  const [active,setActive]=useState("quality");
  const [news,setNews]=useState(false);
  const requestKey=`${symbol}:${sourceId??""}:${retry}`;
  const data=result?.key===requestKey?result.data:null;
  const failed=result?.key===requestKey&&result.failed;
  useEffect(()=>{let disposed=false;getFinancialHealth(symbol,sourceId).then(value=>{if(!disposed)setResult({key:requestKey,data:value,failed:false});}).catch(()=>{if(!disposed)setResult({key:requestKey,data:null,failed:true});});return()=>{disposed=true;};},[symbol,sourceId,requestKey]);
  const selected=data?.cards.find(card=>card.key===active);
  const money=(value:number|null,label:string,unit:string)=>unit==="QUOTE_INR"?formatFinancialValue(value,label,"INR","INR_PER_SHARE"):formatFinancialValue(value,label,data?.currency,unit);
  return <section className="my-6 border-y py-6" style={{borderColor:"var(--border)"}} aria-label="Financial health and evidence">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="text-xl font-semibold">How strong is this company?</h3><p className="mt-1 text-sm" style={{color:"var(--text-secondary)"}}>Quality, valuation, growth, momentum & safety · tap a card for its evidence.</p></div>{data && <span className="rounded-full border px-3 py-1 text-xs" style={{borderColor:"var(--border)"}}>Provisional TradON checklist</span>}</div>
    {failed ? <button type="button" className="mt-4 min-h-11 underline" onClick={()=>setRetry(v=>v+1)}>Financial health unavailable · retry</button> : !data ? <p className="mt-4 text-sm" role="status">Reading saved financial evidence…</p> : <>
      <p className="mt-3 text-xs">Annual: {displayResearchDate(data.annual_period)} · Quarter: {displayResearchDate(data.quarterly_period)} · Prices: {displayResearchDate(data.price_period)}{data.price_stale?" (needs refresh)":""}</p>
      <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-5">{data.cards.map(card=><button type="button" key={card.key} aria-expanded={active===card.key} aria-controls={`financial-evidence-${symbol}`} onClick={()=>setActive(card.key)} className="min-h-36 rounded-xl border px-4 py-5 text-center" style={{borderColor:active===card.key?"var(--accent-up)":"var(--border)",backgroundColor:active===card.key?"color-mix(in srgb, var(--accent-up) 8%, var(--surface))":"var(--surface)"}}>
        <span className="block text-xs font-semibold uppercase tracking-wider">{card.title}</span>
        <span className="my-3 flex justify-center gap-1" aria-hidden="true">{Array.from({length:5},(_,i)=><span key={i} className="h-3 w-5 rounded-sm" style={{backgroundColor:card.score!=null&&i<Math.ceil(card.score/20)?color(card.score):"var(--border)"}}/>)}</span>
        <strong className="block text-xl tabular-nums" style={{color:color(card.score)}}>{card.score==null?"Pending":`${card.score}/100`}</strong>
        <span className="mt-1 block text-xs">{card.available_inputs}/{card.total_inputs} inputs available{card.score!=null?" · provisional":""}</span>
      </button>)}</div>
      <p className="mt-3 text-xs" style={{color:"var(--text-secondary)"}}>{data.source_note} A score summarizes these checks; it is not a success probability, credit rating or trading instruction.</p>
      {selected && <div id={`financial-evidence-${symbol}`} className="mt-4 rounded-xl border p-4" style={{borderColor:"var(--border)"}}>
        <h4 className="font-semibold">{selected.title} · inputs & calculation</h4>{selected.reason && <p className="mt-2 text-sm">{selected.reason}</p>}
        {selected.key==="momentum"&&<p className="mt-2 text-xs">{data.momentum_adjustment ? `${data.momentum_source} · ${data.momentum_adjustment} · provider-adjusted closes; adjustments are not independently exchange-reconciled.` : "Stored-price context; verified adjusted history is pending."}</p>}
        {selected.key==="valuation" && <p className="mt-2 text-xs">Calculated multiples use the last completed-session close. Provider ratios remain separate context below; their snapshot was retrieved {displayResearchDate(data.valuation_retrieved_at)}{data.valuation_stale?" · refresh required":""}.</p>}
        {data.comparison&&(selected.key==="growth"||selected.key==="valuation")&&<FinancialPeerEvidence data={data.comparison} dimension={selected.key}/>}
        <div className="mt-3 grid gap-3 md:grid-cols-2">{selected.metrics.map(metric=><div key={metric.key} className="rounded-lg border p-3" style={{borderColor:"var(--border)"}}><div className="flex justify-between gap-3"><span className="text-sm">{metric.label}</span><strong className="whitespace-nowrap text-sm tabular-nums">{money(metric.value,metric.label,metric.unit)}</strong></div><p className="mt-2 text-xs" style={{color:"var(--text-secondary)"}}>{metric.formula} · {displayResearchDate(metric.period)}</p>{metric.reason && <p className="mt-2 text-xs">{metric.reason}</p>}{metric.inputs.length>0 && <details className="mt-2 text-xs"><summary className="min-h-11 cursor-pointer py-3 font-semibold">View original inputs</summary><ul className="space-y-2">{metric.inputs.map((input,i)=><li key={i} className="flex flex-wrap justify-between gap-2"><span>{input.label} · {displayResearchDate(input.period)}</span><span className="tabular-nums">{money(input.value,input.label,input.unit)}</span></li>)}</ul></details>}</div>)}</div>
        {selected.context_metrics&&<details className="mt-4 text-xs"><summary className="min-h-11 cursor-pointer py-3 font-semibold">{selected.key==="growth"?"Annual growth · separate context":"Provider multiples · separate context"}</summary><p>These values do not contribute to the peer score above.</p><ul className="mt-3 space-y-3">{selected.context_metrics.map(metric=><li key={metric.key}><strong>{metric.label}: {money(metric.value,metric.label,metric.unit)}</strong><p className="mt-1">{metric.formula} · {displayResearchDate(metric.period)}</p>{metric.reason&&<p className="mt-1">{metric.reason}</p>}</li>)}</ul></details>}
      </div>}
      <div className="mt-5 grid gap-4 lg:grid-cols-2"><section className="rounded-xl border p-4" style={{borderColor:"var(--border)"}} aria-label="Financial strengths and risks"><h4 className="font-semibold">Observed strengths & review flags</h4><p className="mt-2 text-sm">{data.summary}</p><ul className="mt-3 space-y-3">{data.flags.map((flag,i)=><li key={i} className="border-l-2 pl-3" style={{borderColor:flag.kind==="STRENGTH"?"var(--accent-up)":flag.kind==="RISK"?"var(--down)":"var(--warning-text)"}}><p className="text-sm font-semibold">{flag.kind==="STRENGTH"?"Strength":flag.kind==="RISK"?"Risk":"Review"} · {flag.title}</p><p className="mt-1 text-xs">{flag.detail}</p></li>)}</ul>{!data.flags.length&&<p className="mt-3 text-sm">More reported history is needed before financial strengths or risks can be assessed.</p>}</section>
        <section className="rounded-xl border p-4" style={{borderColor:"var(--border)"}}><h4 className="font-semibold">Company & industry news</h4><p className="mt-2 text-sm">Read dated headlines alongside the financial evidence.</p><details className="mt-3" onToggle={event=>setNews(event.currentTarget.open)}><summary className="min-h-11 cursor-pointer py-3 text-sm font-semibold">Open recent news</summary>{news&&<IndustryNewsFeed symbol={symbol}/>}</details><p className="mt-3 text-xs">News does not change the financial score. Auditor and filing flags need separate official-document verification.</p></section></div>
      <details className="mt-4"><summary className="min-h-11 cursor-pointer py-3 text-sm font-semibold">Methodology & remaining data</summary><p className="mt-2 text-sm">{data.methodology.label}</p><ul className="mt-3 list-disc space-y-2 pl-5 text-xs">{data.methodology.rules.map(rule=><li key={rule}>{rule}</li>)}</ul><div className="mt-4 space-y-3">{data.data_plan.map(plan=><div key={plan.data} className="rounded-lg border p-3 text-xs" style={{borderColor:"var(--border)"}}><strong>{plan.state} · {plan.data}</strong><p className="mt-1">{plan.source}{plan.url&&<> · <a className="underline" href={plan.url} target="_blank" rel="noreferrer">Source reference</a></>}</p></div>)}</div></details>
    </>}
  </section>;
}
