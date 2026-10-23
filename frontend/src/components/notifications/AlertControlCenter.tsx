"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

type Delivery = { category: string; status: string; recipient_type: string; attempted_at: string | null; delivered_at: string | null; provider_message_id: string | null };
type Workflow = { key: string; title: string; enabled: boolean; destinations: string[]; timing: string; next_eligible_check: string | null; reason: string; scheduler: { state: string; loaded: boolean; last_exit_code: number | null }; latest_delivery: Delivery | null };
type Status = { checked_at: string; workflows: Workflow[]; recent_deliveries: Delivery[]; limitation: string };
function stamp(value: string | null) {
  return value ? new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(value)).replaceAll("/", "-") + " IST" : "Not recorded";
}

export function AlertControlCenter() {
  const [data, setData] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const refresh = useCallback(async () => {
    setLoading(true); setError(null);
    try { setData(await apiFetch<Status>("/api/notifications/telegram/control-center")); }
    catch { setError("Cannot read alert status. Check that JOVADO and the database are running, then retry."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);
  return <section className="mt-5 rounded-2xl border p-5" aria-labelledby="alert-control-title" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <header className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-widest" style={{ color: "var(--accent-up-text)" }}>Actual runs · Actual deliveries</p><h2 id="alert-control-title" className="mt-1 text-xl font-bold">Alert Control Center</h2><p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>A schedule is not delivery proof. Check each workflow below.</p></div><button type="button" disabled={loading} onClick={() => void refresh()} className="min-h-11 rounded-lg border px-4 text-sm font-semibold disabled:opacity-50" style={{ borderColor: "var(--border)" }}>{loading ? "Checking…" : "Check status"}</button></header>
    <div role="status" className="mt-3 text-sm">{error || (data ? `Checked: ${stamp(data.checked_at)}` : "Reading saved delivery evidence…")}</div>
    {data && <><div className="mt-4 grid gap-3 md:grid-cols-2">{data.workflows.map((flow) => <article key={flow.key} className="min-w-0 rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex flex-wrap justify-between gap-2"><h3 className="font-semibold">{flow.title}</h3><span className="text-xs font-bold" style={{ color: flow.enabled ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{flow.enabled ? "POLICY ON" : "PAUSED"}</span></div><p className="mt-2 text-sm">{flow.timing}</p><dl className="mt-3 space-y-2 text-sm"><div><dt className="inline" style={{ color: "var(--text-secondary)" }}>Scheduler: </dt><dd className="inline">{flow.scheduler.state.replaceAll("_", " ")}{flow.scheduler.last_exit_code !== null ? ` · exit ${flow.scheduler.last_exit_code}` : ""}</dd></div><div><dt className="inline" style={{ color: "var(--text-secondary)" }}>Next eligible check: </dt><dd className="inline">{stamp(flow.next_eligible_check)}</dd></div><div><dt className="inline" style={{ color: "var(--text-secondary)" }}>Last delivery: </dt><dd className="inline">{flow.latest_delivery ? `${flow.latest_delivery.status} · ${flow.latest_delivery.recipient_type} · ${stamp(flow.latest_delivery.delivered_at || flow.latest_delivery.attempted_at)}` : "Not verified yet"}</dd></div><div><dt className="inline" style={{ color: "var(--text-secondary)" }}>Routing: </dt><dd className="inline">{flow.destinations.join(" + ") || "No destination enabled"}</dd></div></dl><p className="mt-3 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>{flow.reason}</p></article>)}</div><p className="mt-4 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>{data.limitation}</p><details className="mt-4 rounded-xl border p-4" style={{ borderColor: "var(--border)" }}><summary className="cursor-pointer font-semibold">Recent delivery evidence ({data.recent_deliveries.length})</summary><ul className="mt-3 space-y-3">{data.recent_deliveries.map((item,index) => <li key={index} className="break-words border-t pt-3 text-sm" style={{ borderColor: "var(--border)" }}><strong>{item.category.replaceAll("_", " ")}</strong><p>{item.status} · {item.recipient_type} · {stamp(item.delivered_at || item.attempted_at)}</p><p style={{ color: "var(--text-secondary)" }}>Telegram message ID: {item.provider_message_id || "Not recorded"}</p></li>)}</ul></details></>}
  </section>;
}
