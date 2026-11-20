"use client";

import { useState } from "react";
import { apiFetch, ApiError } from "@/lib/api";

type Preview = {
  preview_id: string;
  generated_at: string;
  cash_as_of: string;
  image_data_url: string;
  view_mode?: string;
  issues?: string[];
  design_preview?: boolean;
  sources: { name: string; provider: string | null; status: string | null; as_of: string | null; reason: string | null }[];
};
const stamp = (value: string) => new Date(value).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });

export function MorningBriefRefresh() {
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [sent, setSent] = useState(false);
  const [review, setReview] = useState(false);
  async function refresh() {
    setBusy(true); setMessage(""); setPreview(null); setSent(false);
    try {
      setPreview(await apiFetch<Preview>("/api/notifications/telegram/morning-brief/preview", { method: "POST" }));
    } catch (error) {
      setMessage(error instanceof ApiError ? error.message : "Refresh failed. Please try again.");
    } finally { setBusy(false); }
  }
  async function send() {
    if (!preview) return;
    setBusy(true); setMessage("");
    try {
      const result = await apiFetch<{ status: string; message: string }>("/api/notifications/telegram/morning-brief/send", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preview_id: preview.preview_id }),
      });
      setMessage(result.message); setSent(result.status === "DELIVERED"); setReview(result.status === "DELIVERY_REVIEW");
    } catch (error) {
      // A lost response may follow an accepted send. Keep this preview for safe retry.
      setMessage(error instanceof ApiError ? error.message : "Delivery response unavailable. Retry Send using this same preview; do not refresh to resend.");
    } finally { setBusy(false); }
  }
  return <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
    <h2 className="text-xl font-bold">Morning Brief · Refresh &amp; preview</h2>
    <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>After reconnecting Upstox, refresh the brief here. Preview does not send a message. Completed NSE data stays dated; Yahoo quotes are labelled delayed.</p>
    <div className="mt-4 flex flex-wrap gap-3">
      <button type="button" onClick={() => void refresh()} disabled={busy || review} className="rounded-lg border px-4 py-2 font-semibold disabled:opacity-50" style={{ borderColor: "var(--border)" }}>{busy && !preview ? "Refreshing Morning Brief…" : "Refresh Morning Brief"}</button>
      {preview && <button type="button" onClick={() => void send()} disabled={busy || sent || review} className="rounded-lg px-4 py-2 font-semibold disabled:opacity-50" style={{ background: "var(--accent-dim)", color: "var(--accent-up-text)" }}>{sent ? "Delivered" : busy ? "Sending…" : "Send Updated Brief"}</button>}
    </div>
    {message && <p role="status" className="mt-3 text-sm">{message}</p>}
    {preview && <div className="mt-4">
      {preview.design_preview && <p className="mb-2 text-sm font-semibold">Design preview · {preview.view_mode} · Automatic Telegram brief keeps its existing layout until approved.</p>}
      {preview.issues?.map((issue, i) => <p className="mb-2 text-sm" key={i}>{issue}</p>)}
      <p className="mb-3 text-sm">Generated {stamp(preview.generated_at)} IST · NSE completed close {preview.cash_as_of} · Preview valid for 15 minutes.</p>
      <img src={preview.image_data_url} alt="Refreshed TradON Morning Brief with dated NSE data and quote sources" width={1500} height={1620} className="h-auto w-full max-w-3xl rounded-xl border" style={{ borderColor: "var(--border)" }} />
      <details className="mt-3 text-sm"><summary className="cursor-pointer font-semibold">Quote sources, observation times &amp; unavailable details</summary><div className="mt-2 overflow-x-auto"><table className="w-full text-left"><thead><tr>{["Quote", "Source", "Status", "Observed", "Details"].map(h => <th key={h} className="p-2">{h}</th>)}</tr></thead><tbody>{preview.sources.map((row, i) => <tr key={`${row.name}-${i}`}><td className="p-2">{row.name || "Unavailable"}</td><td className="p-2">{row.provider || "Unavailable"}</td><td className="p-2">{row.status || "UNAVAILABLE"}</td><td className="p-2">{row.as_of ? `${stamp(row.as_of)} IST` : "Unavailable"}</td><td className="p-2">{row.reason || "—"}</td></tr>)}</tbody></table></div></details>
    </div>}
  </section>;
}
