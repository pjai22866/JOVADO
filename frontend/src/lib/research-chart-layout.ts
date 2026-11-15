import type { CanonicalResearchReport, ResearchTimeframe } from "../types/research-v2.ts";

/** lightweight-charts appends panes: create Volume, RSI and Relative Strength in order. */
export function researchPaneLayout(hasVolume: boolean, showRsi: boolean, showRelativeStrength = false) {
  return {
    volume: hasVolume ? 1 : null,
    rsi: showRsi ? (hasVolume ? 2 : 1) : null,
    relativeStrength: showRelativeStrength ? 1 + Number(hasVolume) + Number(showRsi) : null,
    priceWeight: 6.4,
    volumeWeight: 1.4,
    rsiWeight: 2.2,
    relativeStrengthWeight: 2.2,
  };
}

export function researchTimeframeRows(report?: CanonicalResearchReport) {
  const frames: Array<{frame: ResearchTimeframe; label: string}> = [
    {frame:"M",label:"1M"},{frame:"W",label:"1W"},{frame:"D",label:"1D"},{frame:"1H",label:"1H"},{frame:"15m",label:"15m"},
  ];
  return frames.map(({frame,label})=>{
    const trend = report?.reports.trend.timeframes.find(row=>row.timeframe===frame);
    const rsi = report?.reports.rsi_momentum.timeframes.find(row=>row.timeframe===frame);
    const value = rsi?.rsi14 == null ? null : Number(rsi.rsi14);
    return { frame,label,trend:trend?.status==="READY"?trend.state:null,
      health:trend?.status==="READY"?trend.health?.state??null:null,
      rsi:rsi?.status==="READY" && value!=null && Number.isFinite(value) ? value : null,
      confirmedThrough:trend?.confirmed_through??null,
      reason:trend?.status!=="READY"?trend?.reason??"Confirmed trend unavailable":null };
  });
}
