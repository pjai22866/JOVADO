"use client";
import { useEffect, useState } from "react";
type Report = {kind:string;title:string;filename:string;updated_at:number;url:string};
export function LocalReportsPanel() {
  const [reports,setReports]=useState<Report[]>([]);
  const [error,setError]=useState(false);
  useEffect(()=>{let active=true;fetch('/api/jovado/api/notifications/reports',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(data=>{if(active)setReports(data.reports)}).catch(()=>{if(active)setError(true)});return()=>{active=false}},[]);
  return <section className="mx-auto mb-6 max-w-7xl rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-6">
    <h2 className="text-xl font-semibold">Automatic reports</h2>
    <p className="mt-2 text-sm text-[var(--muted)]">Daily Closing PDF: 20:45 IST · Delivery Radar: 21:00 IST · GCD Monthly: month end 21:15 IST. The monthly report is available here for download.</p>
    {error?<p className="mt-4">Reports could not load. Please refresh.</p>:reports.length===0?<p className="mt-4 text-sm text-[var(--muted)]">Prepared reports will appear here after the next eligible session. Historical previews are kept separate.</p>:<ul className="mt-4 grid gap-3 md:grid-cols-2">{reports.slice(0,30).map(r=><li key={r.url}><a className="flex items-center justify-between gap-4 rounded-xl border border-[var(--border)] p-3 hover:opacity-80" href={'/api/jovado'+r.url}><span className="min-w-0"><strong className="block text-sm">{r.title}</strong><span className="block break-all text-xs text-[var(--muted)]">{r.filename}</span></span><span className="text-sm font-semibold text-[var(--accent)]">Download ↓</span></a></li>)}</ul>}
  </section>;
}
