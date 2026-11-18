"use client";

import { useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import type { SetupMonitorObservation, SetupMonitorTransition, SymbolMonitorResponse } from "@/types/research-v2";

function label(value: string | null | undefined) {
  if (!value) return "—";
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function tone(state: SetupMonitorObservation["overall_state"]) {
  if (state === "ENTRY_READY") return { text: "var(--accent-up-text)", border: "var(--accent-up)", bg: "var(--status-ready-bg)" };
  if (state === "ARMED" || state === "TRIGGER_PENDING") return { text: "var(--warning-text)", border: "var(--warning-text)", bg: "var(--warning-tint-bg)" };
  if (state === "BLOCKED" || state === "INVALIDATED" || state === "EXPIRED") return { text: "var(--down-text)", border: "var(--down)", bg: "var(--down-tint-bg)" };
  return { text: "var(--text-secondary)", border: "var(--border)", bg: "var(--bg)" };
}

function formatTime(value: string | null | undefined) {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }) + " IST";
}

function TransitionBanner({ transition }: { transition: SetupMonitorTransition }) {
  const changed = transition.changed;
  return (
    <div className="mt-4 rounded-xl border px-3 py-3" style={{ borderColor: changed ? "var(--warning-text)" : "var(--border)", backgroundColor: changed ? "var(--warning-tint-bg)" : "var(--bg)" }} aria-live={changed ? "polite" : "off"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[10px] font-semibold uppercase tracking-[0.16em]" style={{ color: changed ? "var(--warning-text)" : "var(--text-secondary)" }}>
          {changed ? "State transition detected" : "No state transition"}
        </span>
        <span className="text-[10px] font-bold uppercase tracking-wider" style={{ color: changed ? "var(--warning-text)" : "var(--text-secondary)" }}>{label(transition.kind)}</span>
      </div>
      <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-primary)" }}>{transition.message}</p>
      {transition.alert_eligible && <p className="mt-1 text-xs font-semibold" style={{ color: "var(--accent-up-text)" }}>Entry-ready transition recorded. No order was placed.</p>}
    </div>
  );
}

export function LiveSetupMonitorCard({ response, loading, error }: { response?: SymbolMonitorResponse; loading?: boolean; error?: string | null }) {
  const [timeframe, setTimeframe] = useState("1H");
  const [visible, setVisible] = useState(10);
  if (!response && !loading && !error) return null;
  const observation = response?.monitor.observation;
  const transition = response?.monitor.transition;
  const activeTone = observation ? tone(observation.overall_state) : tone("UNAVAILABLE");
  const history = (response?.recent_events ?? []).flatMap(event =>
    (event.lane_changes ?? []).filter(change => change.timeframe === timeframe).map(change => ({ event, change }))
  );

  return (
    <GlassCard className="p-4" aria-labelledby="live-setup-monitor-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em]" style={{ color: "var(--accent-up-text)" }}>Confirmed-candle monitor</p>
          <h2 id="live-setup-monitor-title" className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>Live setup monitor</h2>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Daily, 1H and 15m history. Background checks continue with the TradON server running, even after this page closes. Check the last successful update below.</p>
          {observation?.profile_name && <p className="mt-2 text-[11px] font-semibold" style={{ color: "var(--accent-up-text)" }}>{observation.profile_name} · confirm {observation.confirmation_timeframe ?? "—"} · enter {observation.entry_timeframe ?? "—"} · {label(observation.entry_mode)}</p>}
        </div>
        {observation && <span className="rounded-full border px-3 py-1 text-[10px] font-bold uppercase tracking-wider" style={{ color: activeTone.text, borderColor: activeTone.border, backgroundColor: activeTone.bg }}>{label(observation.overall_state)}</span>}
      </div>

      {loading && <p className="mt-4 text-sm" style={{ color: "var(--warning-text)" }}>Checking the latest confirmed candle state…</p>}
      {error && <p role="alert" className="mt-4 text-sm" style={{ color: "var(--down-text)" }}>{error}</p>}
      {observation && transition && (
        <>
          <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <div><div className="text-[10px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Preferred setup</div><div className="mt-1 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{label(observation.overall_family)}</div></div>
            <div><div className="text-[10px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Timeframe</div><div className="mt-1 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{observation.overall_timeframe ?? "—"}</div></div>
            <div><div className="text-[10px] uppercase tracking-wider" style={{ color: observation.overall_direction === "LONG" ? "var(--accent-up-text)" : observation.overall_direction === "SHORT" ? "var(--down-text)" : "var(--text-primary)" }}>Direction</div><div className="mt-1 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{observation.overall_direction ?? "—"}</div></div>
            <div><div className="text-[10px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Last checked</div><div className="mt-1 text-xs font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>{formatTime(observation.observed_at)}</div></div>
          </div>
          <TransitionBanner transition={transition} />
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px]" style={{ color: "var(--text-secondary)" }}>
            <span>{observation.next_confirmation ?? "No pending confirmation."}</span>
            <span>{response.recent_events.length} recorded transition{response.recent_events.length === 1 ? "" : "s"}</span>
          </div>
          <section className="mt-5 border-t pt-4" style={{ borderColor: "var(--border)" }} aria-label="Timeframe setup history">
            <h3 className="text-sm font-semibold">Setup history</h3>
            <div className="my-3 flex flex-wrap gap-2" role="group" aria-label="History timeframe">
              {(["D", "1H", "15m"] as const).map(frame => (
                <button key={frame} type="button" aria-pressed={timeframe === frame}
                  onClick={() => { setTimeframe(frame); setVisible(10); }}
                  className="min-h-11 rounded-lg border px-4 text-sm focus-visible:outline-2 focus-visible:outline-offset-2"
                  style={{ borderColor: timeframe === frame ? "var(--accent-up)" : "var(--border)", color: timeframe === frame ? "var(--accent-up-text)" : "var(--text-secondary)" }}>
                  {frame === "D" ? "Daily" : frame}
                </button>
              ))}
            </div>
            <p className="mb-3 text-xs" style={{ color: "var(--text-secondary)" }}>Recorded observations, not historical replay. Candle reference is the latest confirmed candle used; detected time is when monitoring observed the change. Older overall-only events cannot be split retrospectively.</p>
            {history.length === 0 && <p className="text-sm">No timeframe history recorded yet. The first check creates a baseline.</p>}
            <ol className="space-y-3">
              {history.slice(0, visible).map(({ event, change }) => (
                <li key={`${event.transition_id}-${change.timeframe}`} className="rounded-lg border p-3 text-sm" style={{ borderColor: "var(--border)", background: "var(--bg)" }}>
                  <div className="flex flex-wrap justify-between gap-2"><strong>{label(change.previous?.state ?? "First observation")} → {label(change.current.state)}</strong><span>{label(change.kind)}</span></div>
                  <p className="mt-1">{label(change.current.family)} · {change.current.direction ?? "—"}</p>
                  <p className="mt-1">{change.reason}</p>
                  <div className="mt-2 grid gap-2 text-xs sm:grid-cols-2" style={{ color: "var(--text-secondary)" }}>
                    <span>Detected: {formatTime(event.observed_at)}</span>
                    <span>Candle reference: {formatTime(change.current.confirmed_through)}</span>
                  </div>
                  <p className="mt-2 tabular-nums">Entry: {change.current.entry_price ?? "—"} · SL: {change.current.stop_price ?? "—"} · Target: {change.current.target_price ?? "—"}</p>
                  {change.previous && <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Previous levels — Entry: {change.previous.entry_price ?? "—"} · SL: {change.previous.stop_price ?? "—"} · Target: {change.previous.target_price ?? "—"}</p>}
                  {change.current.next_confirmation && <p className="mt-2 text-xs">Next: {change.current.next_confirmation}</p>}
                </li>
              ))}
            </ol>
            {history.length > visible && <button type="button" className="mt-3 min-h-11 px-3 text-sm underline" onClick={() => setVisible(value => value + 10)}>Show more recorded changes</button>}
            <p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>Showing this timeframe within the latest 100 saved events. Monitoring gaps are not reconstructed.</p>
          </section>
        </>
      )}
    </GlassCard>
  );
}
