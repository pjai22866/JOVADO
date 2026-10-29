import type {FinancialComparison} from "@/lib/api";
import {displayResearchDate} from "@/lib/research-snapshot";

const labels:Record<string,string>={eps_ttm_yoy:"EPS growth · TTM YoY",revenue_ttm_yoy:"Revenue growth · TTM YoY",trailing_pe:"P/E · TTM",price_to_book:"P/B"};
const number=(value:number|null)=>value==null?"Pending":value.toLocaleString("en-IN",{maximumFractionDigits:2});

export function FinancialPeerEvidence({data,dimension}:{data:FinancialComparison;dimension:"growth"|"valuation"}) {
  const score=data[dimension];
  return <section className="mt-4 space-y-4" aria-label={`${dimension} peer calculation`}>
    <div className="rounded-lg border p-3 text-sm" style={{borderColor:"var(--border)"}}>
      <p className="font-semibold">{score.peer_count} comparable peers · {score.minimum_peers} required</p>
      <p className="mt-1">{data.industry??"Industry needs verification"} · {data.basis??"Reporting basis pending"}</p>
      <p className="mt-1 text-xs">Statement source: {data.source??"Saved source unavailable"}</p>
      <p className="mt-1 text-xs">Financial period: {displayResearchDate(data.financial_period)} · Price close: {displayResearchDate(data.price_date)}</p>
      {dimension==="growth"&&<p className="mt-2">{data.quarter_coverage.observed}/{data.quarter_coverage.required} quarter dates saved. Every required value and EPS adjustment must also pass review.</p>}
    </div>
    <div className="grid gap-3 md:grid-cols-2">{score.breakdown.map(row=><div key={row.key} className="rounded-lg border p-3" style={{borderColor:"var(--border)"}}>
      <div className="flex flex-wrap justify-between gap-2 text-sm"><strong>{labels[row.key]??row.key}</strong><span>Weight {row.weight}%</span></div>
      <dl className="mt-3 grid grid-cols-2 gap-3 text-xs"><div><dt>Company value</dt><dd className="mt-1 text-base tabular-nums">{number(row.stock_value)}{row.stock_value!=null&&dimension==="growth"?"%":""}</dd></div><div><dt>Peer median</dt><dd className="mt-1 text-base tabular-nums">{number(row.peer_median)}{row.peer_median!=null&&dimension==="growth"?"%":""}</dd></div><div><dt>Metric points / 100</dt><dd className="mt-1 tabular-nums">{number(row.percentile)}</dd></div><div><dt>Weighted contribution</dt><dd className="mt-1 tabular-nums">{number(row.contribution)}</dd></div></dl>
    </div>)}</div>
    <p className="text-xs" style={{color:"var(--text-secondary)"}}>{score.formula} Minimum peer count and weights are provisional research rules.</p>
    <details className="text-xs"><summary className="min-h-11 cursor-pointer py-3 font-semibold">View included and excluded peers ({data.universe_count} classified candidates)</summary>
      {score.peers.length>0?<ul className="space-y-2">{score.peers.map(peer=><li key={peer.symbol}><strong>{peer.symbol}</strong> · {Object.entries(peer.values).map(([key,value])=>`${labels[key]??key}: ${number(value)}`).join(" · ")}</li>)}</ul>:<p>No peers currently pass all comparison checks.</p>}
      {score.excluded.length>0&&<ul className="mt-3 space-y-2">{score.excluded.map(peer=><li key={peer.symbol}><strong>{peer.symbol}</strong> · Excluded: {peer.reasons.join("; ")}</li>)}</ul>}
    </details>
    <details className="text-xs"><summary className="min-h-11 cursor-pointer py-3 font-semibold">What is still needed?</summary><p>Older quarters need reviewed issuer results. Repeating a limited provider download cannot create missing history.</p>
      {data.download_requirements&&<div className="mt-3 space-y-2"><p>{data.download_requirements.note}</p>{Object.entries(data.download_requirements.missing_values).map(([label,periods])=>periods.length>0&&<p key={label}><strong>{label} · collect:</strong> {periods.map(displayResearchDate).join(", ")}</p>)}{Object.entries(data.download_requirements.annual_missing_values).map(([label,periods])=>periods.length>0&&<p key={`annual-${label}`}><strong>{label} · annual history for 5Y CAGR:</strong> {periods.map(displayResearchDate).join(", ")}</p>)}</div>}
      <ul className="mt-3 space-y-3">{data.tasks.map(task=><li key={task.key}><strong>{task.title}</strong><p className="mt-1">{task.reason}</p></li>)}</ul></details>
  </section>;
}
