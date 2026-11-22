"use client";
import { formatFinancialValue } from "@/lib/financial-format";
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { getCompanyFinancials, type CompanyFinancials } from '@/lib/api';
import { ContextVerdictContent } from './ContextVerdictCard';
import { SeasonalitySummaryContent } from './seasonality/SeasonalitySummaryCard';
import { displayResearchDate, finite } from '@/lib/research-snapshot';
import { financialCardMetrics, verifiedFuturesCard, futuresTrendAlignment, adverseMove } from '@/lib/research-card-metrics';
import type { FnoContextReport, TrendTimeframe } from '@/types/research-v2';
import type { MarketParticipation, DeliveryInfo, SeasonalityDetail, ContextVerdictInfo } from '@/types/stock-profile';
import type { GcdCycleReport } from '@/types/gcd';

const unavailable = 'Unavailable';
export const signedPct = (value: unknown) => { const n = finite(value); return n == null ? unavailable : `${n >= 0 ? '+' : ''}${n.toFixed(2)}%`; };
function ratio(value: unknown) { const n = finite(value); return n == null ? unavailable : `${n.toFixed(2)}×`; }
const human = (value: string | null | undefined) => value ? value.toLowerCase().replaceAll('_', ' ') : unavailable;
export function EvidenceLine({label, value}: {label: string; value: ReactNode}) {
  return <div className="flex justify-between gap-3 border-b py-2.5" style={{borderColor:'var(--border)'}}><span className="text-xs" style={{color:'var(--text-secondary)'}}>{label}</span><span className="text-right text-sm tabular-nums">{value}</span></div>;
}
function Note({children}: {children: ReactNode}) { return <p className="text-xs leading-5" style={{color:'var(--text-secondary)'}}>{children}</p>; }
function TabVerdict({verdict}: {verdict:ContextVerdictInfo}) {
  return <div className="border-l-2 py-1 pl-3" style={{borderColor:'var(--border)'}}><ContextVerdictContent verdict={verdict} compact/><Note>Verdict through {displayResearchDate(verdict.confirmed_through)}</Note></div>;
}
function Badge({children, caution = false}: {children: ReactNode; caution?: boolean}) { return <span className="inline-block rounded-full px-2 py-1 text-xs capitalize" style={{color:caution?'var(--warning-text)':'var(--text-primary)',backgroundColor:'var(--surface)'}}>{children}</span>; }
function Inspect({title, children}: {title:string; children:ReactNode}) { return <details className="mt-3 border-t pt-1" style={{borderColor:'var(--border)'}}><summary className="min-h-11 py-3 text-sm font-medium" style={{color:'var(--accent-up-text)'}}>{title}</summary><div className="space-y-2 pb-2">{children}</div></details>; }
function Metric({label,value}: {label:string;value:ReactNode}) { return <div className="min-w-0"><div className="text-xs" style={{color:'var(--text-secondary)'}}>{label}</div><div className="mt-1 text-lg font-semibold tabular-nums">{value}</div></div>; }
function Sparkline({points}: {points: MarketParticipation['sparkline']}) {
  const values = points.filter(p=>finite(p.deliv_pct)!=null).slice(-20);
  if (values.length < 2) return <Note>Delivery trend needs two dated observations.</Note>;
  const min = Math.min(...values.map(p=>p.deliv_pct)), max = Math.max(...values.map(p=>p.deliv_pct));
  const path = values.map((p,i)=>`${i/(values.length-1)*100},${44-(p.deliv_pct-min)/(max-min||1)*36}`).join(' ');
  return <div><svg viewBox="0 0 100 50" preserveAspectRatio="none" className="mt-3 h-14 w-full" role="img" aria-label={`Delivery percentage from ${displayResearchDate(values[0].date)} to ${displayResearchDate(values.at(-1)?.date)}; ${min.toFixed(1)} to ${max.toFixed(1)} percent`}><polyline points={path} fill="none" stroke="var(--accent-up-text)" strokeWidth="1.8" vectorEffect="non-scaling-stroke" /></svg><div className="flex justify-between gap-2 text-xs" style={{color:'var(--text-secondary)'}}><span>{displayResearchDate(values[0].date)}</span><span>Delivery % · {displayResearchDate(values.at(-1)?.date)}</span></div></div>;
}

export function DeliveryCardDetails({data, delivery}: {data:MarketParticipation|null;delivery:DeliveryInfo}) {
  const details = useRef<HTMLDialogElement>(null);
  const detailsTitleId = useId();
  const ready = data?.status === 'READY';
  const money = (value: number | null | undefined) => value == null ? unavailable : `₹${(value/1e7).toFixed(2)} Cr`;
  const latest = data?.delivery.today_pct ?? delivery.today_pct;
  const percent = (n:number|null|undefined) => n == null ? unavailable : `${n.toFixed(2)}%`;
  const quantity = finite(data?.delivery.regular_quantity_ratio);
  const volume = finite(data?.delivery.regular_volume_ratio);
  const deliveryShare = finite(data?.delivery.delivery_pct_ratio);
  const belowAverage = ready && quantity != null && quantity < 1;
  const headline = belowAverage
    ? 'Delivery quantity below average'
    : delivery.verdict?.headline ?? 'Delivery verdict unavailable';
  const summary = belowAverage
    ? 'Fewer shares went to delivery than the average of the prior 20 regular sessions.'
    : delivery.verdict?.summary ?? delivery.reason;
  const headlineColor = belowAverage ? 'var(--warning-text)' : 'var(--text-primary)';
  const weighted = finite(data?.delivery.weighted_delivery_20);
  const obv = data?.obv.status === "READY" ? `${human(data.obv.trend)} / ${human(data.obv.divergence)}` : unavailable;

  return <>
    {data?.settlement?.regime === 'T2T' && <div className="space-y-1"><Badge caution>T2T · {data.settlement.series}</Badge><Note>Mandatory delivery is not buying strength. Review quantity, volume, price and liquidity.</Note></div>}
    {data?.settlement?.baseline_comparable === false && <Note>Settlement series changed or dated coverage is incomplete. A comparable delivery baseline is pending.</Note>}
    <h3 className="rounded-lg px-3 py-2.5 text-base font-semibold leading-snug" style={{
      color: headlineColor,
      backgroundColor: belowAverage
        ? 'color-mix(in srgb, var(--warning-text) 12%, var(--surface))'
        : 'var(--surface)',
    }}>{headline}</h3>
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-1">
      <strong className="text-3xl leading-tight font-semibold tabular-nums">{ratio(quantity)}</strong>
      <span className="text-xs" style={{color:'var(--text-secondary)'}}>Delivery Quantity vs 20D</span>
    </div>
    {summary && <p className="text-sm leading-5" style={{color:'var(--text-secondary)'}}>{summary}</p>}
    {data?.data_as_of && <Note>Delivery session {displayResearchDate(data.data_as_of)}{data.status === 'STALE' ? (data.settlement?.regime === 'T2T' ? ' · current NSE delivery fields not published' : ' · awaiting newer delivery data') : ''}</Note>}
    <EvidenceLine label="Delivery % vs weighted 20D" value={`${percent(latest)} vs ${percent(weighted)}`}/>
    <EvidenceLine label="Traded Volume vs 20D" value={ratio(volume)}/>
    <EvidenceLine label="Prior weighted Delivery % · 5D / 15D" value={`${percent(data?.delivery.weighted_delivery_5)} / ${percent(data?.delivery.weighted_delivery_15)}`}/>
    <EvidenceLine label="OBV / divergence" value={<span className="capitalize">{obv}</span>}/>
    <EvidenceLine label="Price change · 20D" value={signedPct(data?.price.change_20d_pct)}/>
    <EvidenceLine label="Delivery staircase" value={ready ? (data.staircase.active ? `${data.staircase.days} days · ${data.staircase.read ?? 'active'}` : 'Not active') : unavailable}/>
    <EvidenceLine label="Low-volume dry-up" value={ready ? (data.dry_up.is_active ? `${data.dry_up.consecutive_days} days` : 'Not active') : unavailable}/>
    <button type="button" aria-haspopup="dialog" onClick={() => details.current?.showModal()}
      className="min-h-11 text-left text-sm font-semibold" style={{color:'var(--accent-up-text)'}}>
      View delivery details →
    </button>
    <dialog ref={details} aria-labelledby={detailsTitleId}
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-xl overflow-y-auto overscroll-contain border-l p-5 text-sm backdrop:bg-black/50"
      style={{backgroundColor:'var(--surface)', borderColor:'var(--border)', color:'var(--text-primary)'}}>
      <div className="mb-3 flex items-center justify-between gap-3">
        <h3 id={detailsTitleId} className="text-lg font-semibold">Delivery details</h3>
        <form method="dialog">
          <button type="submit" className="min-h-11 px-2 font-semibold" style={{color:'var(--accent-up-text)'}}>Close</button>
        </form>
      </div>
      <div className="space-y-2">
        <div aria-label="Delivery tab verdict">
          {delivery.verdict ? <TabVerdict verdict={delivery.verdict}/> : <Note>{delivery.reason ?? 'Delivery verdict unavailable.'}</Note>}
          {delivery.verdict?.headline.startsWith('Delivery participation ') &&
            <Note>The trend compares the latest five delivery sessions with the preceding 15 sessions.</Note>}
        </div>
        <Sparkline points={ready ? data.sparkline : delivery.sparkline ?? []}/>
        <EvidenceLine label="Delivery % as a multiple of weighted 20D" value={ratio(deliveryShare)}/>
        <Note>Source: stored NSE cash-market daily data. These comparison averages use fixed prior 5, 15 or 20 regular-session windows, excluding the displayed price session. Missing sessions stay Pending; older rows do not replace them.</Note>
        {data?.delivery.regular_delivery_observations != null && <Note>NSE quantity available for {data.delivery.official_prior_delivery_observations ?? 0} of {data.delivery.regular_delivery_observations} valid prior sessions. {data.delivery.session_delivery_quantity_source === "ESTIMATED" ? "Session quantity is estimated." : ""}</Note>}
        <EvidenceLine label="20D average turnover" value={ready ? money(data.liquidity.avg_turnover_20d) : unavailable}/>
        <Note>{ready ? data.signal.note : data?.reason}</Note>
        <EvidenceLine label="5D delivery vs weighted 20D average" value={ready ? ratio(data.delivery.five_vs_20d) : unavailable}/>
        <Note>Delivery, price and OBV describe participation; they do not identify institutional buyers or sellers.</Note>
        <Note>Completed flow through {displayResearchDate(ready ? data.data_as_of : delivery.data_through)}{ready && data.price_data_as_of !== data.data_as_of ? ` · Price through ${displayResearchDate(data.price_data_as_of)}` : ''}</Note>
      </div>
    </dialog>
  </>;
}

export function SeasonalCardDetails({data, gcdYears}: {data:SeasonalityDetail;gcdYears?:number}) {
  const month = data.current_month.month;
  const months = [0,1,2].map(offset=>data.months.find(m=>m.month===(month-1+offset)%12+1));
  const valid = months.filter(m=>m&&finite(m.avg_return)!=null);
  const max = Math.max(1,...valid.map(m=>Math.abs(m!.avg_return)));
  const relative = data.nifty_relative.available?data.nifty_relative.months.find(m=>m.month===month):null;
  return <>
    <div className="border-l-2 py-2 pl-3" aria-label="Seasonality tab summary" style={{borderColor:'var(--border)'}}><SeasonalitySummaryContent summary={data.summary}/></div>
    {months.map((m,i)=><div key={i} className="border-b py-2" style={{borderColor:'var(--border)'}}><div className="flex justify-between gap-2"><span>{i===0?'Current':i===1?'Next':'Next +2'} · {m?.month_name ?? unavailable}</span><strong className="tabular-nums">{signedPct(m?.avg_return)}</strong></div><div className="my-2 h-1 rounded-full" style={{backgroundColor:'var(--surface)'}}>{m&&finite(m.avg_return)!=null&&<div className="h-full rounded-full" style={{width:`${Math.abs(m.avg_return)/max*100}%`,backgroundColor:m.avg_return<0?'var(--down)':'var(--accent-up)'}}/>}</div><Note>{m?`Median ${signedPct(m.median_return)} · ${m.win_rate.toFixed(0)}% positive · ${m.years} samples${m.years<5?' · Limited history':''}`:'No completed-month observations'}</Note></div>)}
    <EvidenceLine label={`${data.current_month.month_name} so far · actual MTD`} value={signedPct(data.month_progress.actual_return_pct)}/>
    <EvidenceLine label="Current month · historical worst" value={signedPct(months[0]?.worst_return ?? data.current_month.volatility_min)}/>
    <Inspect title="Inspect seasonal evidence"><EvidenceLine label="Current month vs Nifty · matched years" value={relative?`${relative.alpha>=0?'+':''}${relative.alpha.toFixed(2)} pp · ${relative.overlap_years}Y`:unavailable}/>{months.slice(1).map(m=>m&&<EvidenceLine key={m.month} label={`${m.month_name} historical worst`} value={signedPct(m.worst_return)}/>)}<Note>MTD uses this month’s first session open and latest stored close. Full-month history is not a forecast for the remaining days.</Note>{gcdYears!=null&&<Note>Current-month seasonality: {months[0]?.years ?? 0} completed calendar-month samples. GCD: {gcdYears} date-window years. These use different observation windows; missing calendar months are not filled from GCD.</Note>}</Inspect>
    <Note>Monthly-return master history through {displayResearchDate(data.history_through)} · MTD price data through {displayResearchDate(data.progress_as_of)}</Note>
  </>;
}

export function FuturesCardDetails({fno, verdict, trends}: {fno?:FnoContextReport;verdict?:ContextVerdictInfo;trends?:TrendTimeframe[]}) {
  const card = verifiedFuturesCard(fno);
  const daily = futuresTrendAlignment(card.positioning,trends?.find(t=>t.timeframe==='D'));
  const weekly = futuresTrendAlignment(card.positioning,trends?.find(t=>t.timeframe==='W'));
  return <><div aria-label="F&O tab verdict">{verdict ? <TabVerdict verdict={verdict}/> : <Note>{fno?.reason ?? 'F&O verdict unavailable.'}</Note>}</div><Note>Stock futures · same contract</Note><p className="font-medium">Expiry · {displayResearchDate(card.expiry)}</p><div className="grid grid-cols-2 gap-4 border-y py-4" style={{borderColor:'var(--border)'}}><Metric label="Futures price change" value={signedPct(card.price)}/><Metric label="Open interest change" value={signedPct(card.oi)}/></div><EvidenceLine label="Daily / Weekly trend alignment" value={`${daily} / ${weekly}`}/><EvidenceLine label="Eligibility" value={human(fno?.eligibility)}/><Inspect title="Inspect contract & OI"><EvidenceLine label="Reference session" value={displayResearchDate(card.previousDate)}/><EvidenceLine label="Observation session" value={displayResearchDate(card.currentDate)}/><EvidenceLine label="Baseline check" value={card.verified?'Same contract verified':fno?.futures.buildup?.reason ?? 'Comparison unavailable'}/><EvidenceLine label="5D / 20D OI continuity" value="Not verified"/>{fno?.futures.buildup?.evidence.map((text,i)=><Note key={i}>{text}</Note>)}<Note>Positioning follows the existing material-change thresholds. Unverified or stale comparisons are not presented as current price/OI changes.</Note></Inspect><Note>Completed contract evidence · {displayResearchDate(card.currentDate)}</Note></>;
}

export function CycleCardDetails({data}: {data:GcdCycleReport}) {
  const cycle = data.selected_cycle, context = data.decision_context;
  const validation = context?.validation ?? cycle.validation, risk = context?.risk_profile ?? cycle.risk_profile;
  const outcome = data.outcome_tracking.current;
  // Only use a dated boundary for this exact selected anchor; never add calendar days for trading sessions.
  const boundary = outcome?.calendar_anchor === cycle.anchor_date && outcome.exit_date ? outcome.exit_date : null;
  return <><div className="border-l-2 py-2 pl-3" aria-label="GCD tab research summary" style={{borderColor:'var(--border)'}}><p className="text-sm leading-6">{context?.summary ?? 'GCD research summary unavailable.'}</p></div><div className="flex flex-wrap items-center justify-between gap-3 py-2"><div><Note>{human(cycle.direction)} · {human(cycle.state)}</Note><p className="mt-1 text-lg font-semibold">{displayResearchDate(cycle.anchor_date)}{boundary?` → ${displayResearchDate(boundary)}`:''}</p><Note>{cycle.window_sessions} trading sessions{!boundary?' · boundary awaits verified session dates':''}</Note></div><Badge>{cycle.state==='UPCOMING'?`Starts in ${cycle.days_to_window} days`:'Active window · data date'}</Badge></div><div className="grid grid-cols-2 gap-3 border-y py-4 sm:grid-cols-3" style={{borderColor:'var(--border)'}}><Metric label="Historical win rate" value={`${cycle.win_rate_pct.toFixed(0)}% · ${cycle.sample_years}Y`}/><Metric label="Median intended move" value={signedPct(cycle.median_return_pct)}/><Metric label="Held-out validation" value={`${human(validation?.status)}${validation?` · ${validation.test_years}Y`:''}`}/></div>{context?.confirmation&&<><div className="flex justify-between gap-2 pt-3"><span>Current confirmation</span><strong>{context.confirmation.supporting_checks} / {context.confirmation.checks.length} supporting</strong></div><div className="flex flex-wrap gap-2 py-2">{context.confirmation.checks.map(c=><span key={c.key} title={c.detail}><Badge caution={c.status!=='SUPPORTING'}>{c.label} · {human(c.status)}</Badge></span>)}</div></>}<EvidenceLine label="Historical median / worst adverse" value={`${adverseMove(risk?.median_adverse_pct)} / ${adverseMove(risk?.worst_adverse_pct)}`}/><EvidenceLine label="Market regime" value={human(context?.market_regime.overall)}/><Inspect title="Inspect validation & cycle outcomes"><EvidenceLine label="Discovery / held-out" value={validation?`${validation.training_years}Y / ${validation.test_years}Y`:unavailable}/><EvidenceLine label="Held-out win rate / median" value={validation?`${validation.test_win_rate_pct==null?unavailable:validation.test_win_rate_pct.toFixed(0)+'%'} / ${signedPct(validation.test_median_return_pct)}`:unavailable}/><EvidenceLine label="Clean / recovered / failed years" value={`${cycle.clean_years} / ${cycle.recovered_years} / ${cycle.failed_years}`}/><EvidenceLine label="Live outcome" value={outcome?`${human(outcome.status)}${outcome.outcome?' · '+human(outcome.outcome):''}`:data.outcome_tracking.note}/>{context?.confirmation.checks.map(c=><Note key={c.key}>{c.label}: {c.detail}</Note>)}<Note>{validation?.reason}</Note><Note>Historical adverse movement is descriptive risk evidence, not a stop-loss. Current checks do not change historical win rates.</Note></Inspect><Note>Cycle evidence through {displayResearchDate(data.data_as_of)}</Note></>;
}

function ComparisonBars({current,prior,label}:{current:number|null;prior:number|null;label:string}) {
  if(current==null||prior==null||current<0||prior<0)return null;
  const max=Math.max(current,prior,1);
  return <div className="flex h-10 w-12 shrink-0 items-end gap-1" role="img" aria-label={`${label}: prior comparable quarter ${prior.toLocaleString('en-IN')}, latest ${current.toLocaleString('en-IN')} in source units`}><span className="w-4" style={{height:`${prior/max*100}%`,backgroundColor:'var(--accent-up)',opacity:.35}}/><span className="w-4" style={{height:`${current/max*100}%`,backgroundColor:'var(--accent-up)'}}/></div>;
}

export function FinancialCardDetails({symbol}: {symbol:string}) {
  const ref = useRef<HTMLDivElement>(null);
  const [state,setState] = useState<{symbol:string;data:CompanyFinancials|null;error:string|null}>({symbol:'',data:null,error:null});
  const [retry,setRetry] = useState(0);
  useEffect(()=>{let active=true, started=false; const load=()=>{if(started)return;started=true;getCompanyFinancials(symbol).then(data=>{if(active)setState({symbol,data,error:null});}).catch(()=>{if(active)setState({symbol,data:null,error:'Financial statements could not be loaded.'});});};const observer=new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting)){load();observer.disconnect();}},{rootMargin:'500px'});if(ref.current)observer.observe(ref.current);return()=>{active=false;observer.disconnect();};},[symbol,retry]);
  const data = state.symbol===symbol?state.data:null, error = state.symbol===symbol?state.error:null;
  const m=financialCardMetrics(data);
  const money = (value:number|null) => value==null?unavailable:formatFinancialValue(value,'Amount',data?.currency);
  return <div ref={ref} className="space-y-2">{!data?<p role="status">{error ?? 'Reported financial summary loads when this card comes into view.'}{error&&<button type="button" className="ml-2 min-h-11 underline" onClick={()=>setRetry(v=>v+1)}>Retry</button>}</p>:<><p className="leading-6">{m.summary}</p><Note>Quarter ended {displayResearchDate(m.quarter)} · {data.currency??'Currency not supplied'} · Bars: prior / latest comparable quarter</Note>{[['Revenue',m.revenue,m.revenueGrowth,m.previousRevenue],['Net profit',m.profit,m.profitGrowth,m.previousProfit]].map(([label,value,growth,prior])=><div key={String(label)} className="flex flex-wrap items-center justify-between gap-2 border-b py-3" style={{borderColor:'var(--border)'}}><Metric label={String(label)} value={money(value as number|null)}/><span className="text-sm tabular-nums">{growth==null?'YoY unavailable':`${signedPct(growth)} YoY`}</span><ComparisonBars current={value as number|null} prior={prior as number|null} label={String(label)}/><span className="sr-only">Prior comparable quarter: {money(prior as number|null)}</span></div>)}<EvidenceLine label="Operating margin · quarter" value={m.margin==null?unavailable:`${m.margin.toFixed(1)}%${m.marginChange==null?'':` · ${m.marginChange>=0?'+':''}${m.marginChange.toFixed(1)} pp YoY`}`}/><EvidenceLine label={`Operating cash flow · FY ${displayResearchDate(m.cashPeriod)}`} value={money(m.operatingCash)}/><EvidenceLine label="Free cash flow · same FY" value={money(m.freeCash)}/><EvidenceLine label={`Total debt · FY ${displayResearchDate(m.debtPeriod)}`} value={money(m.debt)}/><Inspect title="Inspect statements & reporting basis"><EvidenceLine label={`Prior FY debt · ${displayResearchDate(m.previousDebtPeriod)}`} value={money(m.previousDebt)}/><EvidenceLine label="Debt movement · comparable FY" value={m.debt==null||m.previousDebt==null?unavailable:m.debt===m.previousDebt?'Unchanged':m.debt<m.previousDebt?'Decreased':'Increased'}/><EvidenceLine label="YoY comparison quarter" value={displayResearchDate(m.priorQuarter)}/><Note>{data.basis}</Note><Note>{data.reason}</Note><Note>YoY requires the same quarter a year earlier with a positive baseline. Negative or zero baselines remain visible in the full statements. Annual cash flow is separate from quarterly results.</Note></Inspect><Note>{data.source} · retrieved {displayResearchDate(data.retrieved_at)}. Reported periods are shown above.</Note></>}</div>;
}
