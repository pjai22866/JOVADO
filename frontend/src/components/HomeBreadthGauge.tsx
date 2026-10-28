import type { BreadthSnapshot } from "@/lib/home-breadth";
import type { BreadthPoint } from "@/lib/home-live";
import s from "./TwinPulseHome.module.css";

export function HomeBreadthGauge({ snapshot, history = [], reason, closing = false }: {
  snapshot: BreadthSnapshot | null; history?: BreadthPoint[]; reason: string; closing?: boolean;
}) {
  const moving = snapshot ? snapshot.advances + snapshot.declines : 0;
  const share = moving ? snapshot!.advances / moving : null;
  const angle = Math.PI * (1 - (share ?? .5));
  const points = history.filter(r => Number.isFinite(r.advancing_share) && Number.isFinite(Date.parse(r.as_of)) && r.covered > 0 && r.advances + r.declines > 0).slice(-40);
  const start = points.length ? Date.parse(points[0].as_of) : 0;
  const duration = points.length > 1 ? Date.parse(points.at(-1)!.as_of) - start : 0;
  const trend = duration > 0 ? points.map(r => `${3 + (Date.parse(r.as_of) - start) / duration * 234},${47 - r.advancing_share / 100 * 44}`).join(" ") : "";
  const ratio = snapshot && snapshot.declines > 0 ? `${(snapshot.advances / snapshot.declines).toFixed(2)} : 1` : snapshot && snapshot.advances > 0 ? "No declines" : "—";
  return <div className={s.breadthTile}>
    <div className={s.quoteName}>{closing ? "Closing participation" : "Current-session participation"}</div>
    <svg className={s.gauge} viewBox="0 0 240 150" role="img" aria-label={share === null ? "Current breadth unavailable" : `${(share * 100).toFixed(1)} percent of moving covered stocks advancing`}>
      <path className={s.gaugeTrack} d="M20 120 A100 100 0 0 1 220 120" />
      <path className={s.gaugeDown} d="M20 120 A100 100 0 0 1 220 120" pathLength="100" strokeDasharray="33 67" />
      <path className={s.gaugeMiddle} d="M20 120 A100 100 0 0 1 220 120" pathLength="100" strokeDasharray="34 66" strokeDashoffset="-33" />
      <path className={s.gaugeUp} d="M20 120 A100 100 0 0 1 220 120" pathLength="100" strokeDasharray="33 67" strokeDashoffset="-67" />
      <text x="20" y="145" textAnchor="middle">0</text><text x="120" y="10" textAnchor="middle">50</text><text x="220" y="145" textAnchor="middle">100</text>
      {share !== null && <><line className={s.gaugeNeedle} x1="120" y1="120" x2={120 + Math.cos(angle) * 78} y2={120 - Math.sin(angle) * 78} /><circle cx="120" cy="120" r="5" className={s.gaugeHub} /></>}
      <text x="120" y="92" className={s.gaugeValue} textAnchor="middle">{share === null ? "—" : `${(share * 100).toFixed(0)}%`}</text>
      <text x="120" y="108" textAnchor="middle">advancing share</text>
    </svg>
    {snapshot ? <><div className={s.breadthNumbers}><strong className={s.up}>{snapshot.advances.toLocaleString("en-IN")}<small>Advancing</small></strong><strong className={s.down}>{snapshot.declines.toLocaleString("en-IN")}<small>Declining</small></strong><strong>{snapshot.unchanged}<small>Unchanged</small></strong></div><p className={s.meta}>A/D {ratio} · {snapshot.covered}/{snapshot.universe} covered</p></> : <p className={s.meta} role="status">{reason}</p>}
    {snapshot && <p className={s.meta}>Moving stocks only in gauge · Missing quotes excluded.</p>}
    {snapshot && trend ? <div className={s.breadthTrend}><svg viewBox="0 0 240 50" role="img" aria-label={`Observed advancing-share trend, ${points.length} actual acquisitions; changing coverage can affect comparison`}><line x1="0" y1="25" x2="240" y2="25" /><polyline points={trend} /></svg><small>Observed this session · {points.length} samples</small></div> : <small className={s.unit}>{closing ? "Completed-session breadth · Missing prices excluded." : snapshot ? "Session trend builds after two observations." : "Waiting for current-session breadth."}</small>}
  </div>;
}
