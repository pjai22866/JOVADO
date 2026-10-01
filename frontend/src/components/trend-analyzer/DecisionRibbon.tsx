import { GlassCard } from "@/components/ui/GlassCard";
import type { CanonicalResearchReport, ResearchTimeframe } from "@/types/research-v2";

function humanize(value: string | null | undefined) {
  if (!value) return "—";
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function level(report: CanonicalResearchReport, timeframe: ResearchTimeframe, role: "SUPPORT" | "RESISTANCE") {
  const frame = report.reports.support_resistance.timeframes.find((item) => item.timeframe === timeframe);
  return frame?.zones
    .filter((zone) => zone.current_role === role && !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle))
    .sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))[0] ?? null;
}

function Pill({ label, value, detail, tone = "neutral" }: { label: string; value: string; detail: string; tone?: "up" | "down" | "warning" | "neutral" }) {
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : tone === "warning" ? "var(--warning-text)" : "var(--text-primary)";
  return (
    <details className="min-w-[132px] flex-1 rounded-lg border px-2.5 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
      <summary className="cursor-pointer list-none">
        <span className="block text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>{label}</span>
        <span className="mt-0.5 block truncate text-xs font-semibold" style={{ color }}>{value}</span>
      </summary>
      <p className="mt-2 text-[10px] leading-4" style={{ color: "var(--text-secondary)" }}>{detail}</p>
    </details>
  );
}

export function DecisionRibbon({ report }: { report: CanonicalResearchReport }) {
  const monthlySupport = level(report, "M", "SUPPORT");
  const weeklySupport = level(report, "W", "SUPPORT");
  const weeklyLiquidity = report.reports.liquidity.timeframes.find((item) => item.timeframe === "W")?.pools.find((pool) => pool.event);
  const hourlyFormation = report.reports.candle_formations.timeframes.find((item) => item.timeframe === "1H");
  const entryLane = report.strategy_registry?.lanes.find((lane) => lane.timeframe === "15m");
  const entryCandidate = entryLane?.candidates.find((candidate) => candidate.candidate_id === (entryLane.preferred_candidate_id ?? entryLane.focus_candidate_id));
  const delivery = report.reports.delivery_volume.delivery;
  const seasonality = report.reports.seasonality?.profiles.find((item) => item.month === new Date(report.as_of).getMonth() + 1);
  const fno = report.reports.fno_context;
  const price = (zone: typeof monthlySupport) => zone ? `₹${Number(zone.lower).toLocaleString("en-IN", { maximumFractionDigits: 2 })}–₹${Number(zone.upper).toLocaleString("en-IN", { maximumFractionDigits: 2 })}` : "Not found";
  return (
    <GlassCard className="p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em]" style={{ color: "var(--accent-up-text)" }}>One-line market map</p>
          <p className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>Monthly → Weekly → 1H → 15m · expand any item for context</p>
        </div>
        <span className="text-[10px] font-bold uppercase tracking-wider" style={{ color: report.trade_setup.entry_ready ? "var(--accent-up-text)" : "var(--warning-text)" }}>{humanize(report.trade_setup.state)}</span>
      </div>
      <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
        <Pill label="M support" value={price(monthlySupport)} detail={monthlySupport ? `${humanize(monthlySupport.hierarchy)} · ${humanize(monthlySupport.lifecycle)}` : "No active monthly support zone."} tone={monthlySupport ? "up" : "neutral"} />
        <Pill label="W support" value={price(weeklySupport)} detail={weeklySupport ? `${humanize(weeklySupport.hierarchy)} · ${humanize(weeklySupport.lifecycle)}` : "No active weekly support zone."} tone={weeklySupport ? "up" : "neutral"} />
        <Pill label="W liquidity" value={weeklyLiquidity ? humanize(weeklyLiquidity.event?.direction) : "No sweep"} detail={weeklyLiquidity ? `Pool ${weeklyLiquidity.lower}–${weeklyLiquidity.upper} · ${humanize(weeklyLiquidity.event?.lifecycle)}` : "No confirmed weekly liquidity sweep in the current snapshot."} tone={weeklyLiquidity ? "warning" : "neutral"} />
        <Pill label="1H formation" value={hourlyFormation?.primary_pattern ? humanize(hourlyFormation.primary_pattern.pattern) : "Waiting"} detail={hourlyFormation?.primary_pattern?.evidence.join(" · ") ?? hourlyFormation?.reason ?? "No confirmed 1H formation."} tone={hourlyFormation?.primary_pattern ? "warning" : "neutral"} />
        <Pill label="15m setup" value={entryCandidate ? humanize(entryCandidate.state) : "Unavailable"} detail={entryCandidate ? `${humanize(entryCandidate.family)} · ${entryCandidate.pending_confirmations[0] ?? entryCandidate.reason}` : "No 15m strategy candidate."} tone={entryCandidate?.entry_ready ? "up" : "warning"} />
        <Pill label="Delivery" value={delivery.participation ? humanize(delivery.participation) : "Unavailable"} detail={delivery.reason ?? `Current ${delivery.current_delivery_pct ?? "—"} vs baseline ${delivery.baseline_delivery_pct ?? "—"}.`} tone={delivery.participation?.includes("STRONG") ? "up" : "neutral"} />
        <Pill label="Seasonality" value={seasonality?.mean_return_pct == null ? "Unavailable" : `${Number(seasonality.mean_return_pct).toFixed(2)}% avg`} detail={seasonality ? `${seasonality.month_name} · ${humanize(seasonality.sample_tier)} · positive ${seasonality.positive_frequency_pct ?? "—"}%` : report.reports.seasonality?.reason ?? "No seasonality profile."} tone={seasonality?.mean_return_pct != null && Number(seasonality.mean_return_pct) > 0 ? "up" : "neutral"} />
        <Pill label="F&O" value={fno ? humanize(fno.eligibility) : "Unavailable"} detail={fno?.reason ?? "F&O context not available for this instrument."} tone={fno?.eligibility === "ELIGIBLE" ? "up" : "neutral"} />
      </div>
    </GlassCard>
  );
}
