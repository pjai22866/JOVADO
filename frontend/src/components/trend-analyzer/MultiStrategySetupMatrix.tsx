import { GlassCard } from "@/components/ui/GlassCard";
import type {
  MultiStrategySetupReport,
  NumericValue,
  StrategyCandidate,
  TimeframeStrategyLane,
  TradeSetupState,
} from "@/types/research-v2";

const LANE_LABELS = {
  D: { title: "Daily", subtitle: "Swing · Monthly + Weekly context" },
  "1H": { title: "1 Hour", subtitle: "Short swing · Weekly + Daily context" },
  "15m": { title: "15 Minutes", subtitle: "Intraday · Daily + 1H context" },
} as const;

const FAMILY_LABELS: Record<StrategyCandidate["family"], string> = {
  LIQUIDITY_SWEEP_PULLBACK: "Liquidity sweep pullback",
  EMA_TREND_PULLBACK: "EMA trend pullback",
  BREAKOUT_RETEST: "Breakout retest",
  RANGE_ROTATION: "Range rotation",
  HTF_REVERSAL: "HTF reversal",
  COMPRESSION_RELEASE: "Compression release",
  OPENING_RANGE_RETEST: "Opening-range retest",
  VWAP_RECLAIM: "VWAP reclaim",
  PRIOR_PERIOD_LIQUIDITY: "Prior-period liquidity",
};

function words(value: string) {
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function price(value: NumericValue | null) {
  if (value === null) return "Locked";
  return `₹${Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function stateTone(state: TradeSetupState) {
  if (state === "ENTRY_READY") return { color: "var(--accent-up-text)", border: "var(--accent-up)", bg: "var(--status-ready-bg)" };
  if (state === "ARMED" || state === "TRIGGER_PENDING") return { color: "var(--warning-text)", border: "var(--warning-text)", bg: "var(--warning-tint-bg)" };
  if (state === "BLOCKED" || state === "INVALIDATED" || state === "EXPIRED") return { color: "var(--down-text)", border: "var(--down)", bg: "var(--down-tint-bg)" };
  return { color: "var(--text-secondary)", border: "var(--border)", bg: "var(--bg)" };
}

function candidateById(lane: TimeframeStrategyLane, candidateId: string | null) {
  return lane.candidates.find((candidate) => candidate.candidate_id === candidateId) ?? null;
}

function PricePlan({ candidate }: { candidate: StrategyCandidate }) {
  if (!candidate.entry_ready) {
    const next = candidate.pending_confirmations[0] ?? candidate.blockers[0] ?? candidate.reason;
    return (
      <div className="mt-4 rounded-xl border px-3 py-3 text-xs leading-5" style={{ borderColor: "var(--border)", color: "var(--text-secondary)", backgroundColor: "var(--bg)" }}>
        <span className="font-semibold" style={{ color: "var(--text-primary)" }}>Next confirmation: </span>{next}
      </div>
    );
  }

  const items = [
    ["Entry", price(candidate.plan.entry_price)],
    ["Stop", price(candidate.plan.buffered_stop_price)],
    ["Target", price(candidate.plan.target_price)],
    ["R : R", candidate.plan.reward_to_risk === null ? "Locked" : `1 : ${Number(candidate.plan.reward_to_risk).toFixed(2)}`],
  ];
  return (
    <div className="mt-4">
      {candidate.plan.target_basis && <p className="mb-2 text-[11px] leading-4" style={{ color: "var(--text-secondary)" }}>Target basis: {words(candidate.plan.target_basis)}</p>}
      <div className="grid grid-cols-2 gap-2">
      {items.map(([label, value]) => (
        <div key={label} className="rounded-xl border px-3 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
          <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>{label}</div>
          <div className="mt-1 text-sm font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>{value}</div>
        </div>
      ))}
      </div>
    </div>
  );
}

function profileRole(
  timeframe: TimeframeStrategyLane["timeframe"],
  profile: MultiStrategySetupReport["personal_profile"],
) {
  if (!profile) return null;
  if (timeframe === profile.entry_timeframe) return "Execution timeframe";
  if (timeframe === profile.confirmation_timeframe) return "Confirmation timeframe";
  if (profile.anchor_timeframes.includes(timeframe)) return "Higher-timeframe context";
  return "Supporting timeframe";
}

function LaneCard({ lane, profile }: { lane: TimeframeStrategyLane; profile: MultiStrategySetupReport["personal_profile"] }) {
  const selected = candidateById(lane, lane.preferred_candidate_id) ?? candidateById(lane, lane.focus_candidate_id);
  const tone = selected ? stateTone(selected.state) : stateTone("UNAVAILABLE");
  const labels = LANE_LABELS[lane.timeframe];
  const role = profileRole(lane.timeframe, profile);

  return (
    <GlassCard className="min-w-0 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>{labels.title}</h3>
            <span className="rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>{words(lane.regime)}</span>
          </div>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{labels.subtitle}</p>
          {role && <p className="mt-1 text-[10px] font-semibold uppercase tracking-[0.12em]" style={{ color: lane.timeframe === profile?.entry_timeframe ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{role}</p>}
        </div>
        <span className="shrink-0 rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider" style={{ color: tone.color, borderColor: tone.border, backgroundColor: tone.bg }}>
          {lane.conflict ? "Conflict" : lane.ready_count > 0 ? `${lane.ready_count} ready` : "No entry"}
        </span>
      </div>

      {selected ? (
        <div className="mt-4">
          <div className="text-[10px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--text-secondary)" }}>
            {lane.preferred_candidate_id ? "Preferred now" : "Closest developing setup"}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <div className="text-base font-semibold" style={{ color: "var(--text-primary)" }}>{FAMILY_LABELS[selected.family]}</div>
            <span className="rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider" style={{ color: tone.color, borderColor: tone.border, backgroundColor: tone.bg }}>{words(selected.state)}</span>
            <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: selected.direction === "LONG" ? "var(--accent-up-text)" : selected.direction === "SHORT" ? "var(--down-text)" : "var(--text-secondary)" }}>{selected.direction}</span>
          </div>
          <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{selected.headline}</p>
          <PricePlan candidate={selected} />
        </div>
      ) : (
        <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>This timeframe does not have enough confirmed data.</p>
      )}

      <details className="group mt-4 border-t pt-3" style={{ borderColor: "var(--border)" }}>
        <summary className="cursor-pointer list-none text-xs font-semibold" style={{ color: "var(--accent-up-text)" }}>
          Review all {lane.candidates.length} setup families <span aria-hidden="true" className="ml-1 inline-block transition-transform group-open:rotate-90">›</span>
        </summary>
        <div className="mt-3 space-y-2">
          {lane.candidates.map((candidate) => {
            const candidateTone = stateTone(candidate.state);
            return (
              <div key={candidate.candidate_id} className="rounded-xl border px-3 py-2.5" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
                <div className="flex items-center justify-between gap-3">
                  <span className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>{FAMILY_LABELS[candidate.family]}</span>
                  <span className="shrink-0 text-[10px] font-bold uppercase tracking-wider" style={{ color: candidateTone.color }}>{words(candidate.state)} · {candidate.direction}</span>
                </div>
                <p className="mt-1 text-[11px] leading-4" style={{ color: "var(--text-secondary)" }}>{candidate.headline}</p>
              </div>
            );
          })}
        </div>
      </details>
    </GlassCard>
  );
}

export function MultiStrategySetupMatrix({ registry }: { registry?: MultiStrategySetupReport }) {
  if (!registry) {
    return (
      <GlassCard className="p-4">
        <h2 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>Multi-timeframe setup desk</h2>
        <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>Restart JOVADO once to load the new Daily, 1H and 15m strategy registry. The existing analysis remains available.</p>
      </GlassCard>
    );
  }

  const allCandidates = registry.lanes.flatMap((lane) => lane.candidates);
  const overall = allCandidates.find((candidate) => candidate.candidate_id === registry.overall_preferred_candidate_id) ?? null;
  return (
    <section aria-labelledby="strategy-desk-title" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em]" style={{ color: "var(--accent-up-text)" }}>Hard-gated · no score</p>
          <h2 id="strategy-desk-title" className="mt-1 font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Multi-timeframe setup desk</h2>
          <p className="mt-1 max-w-3xl text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{registry.summary}</p>
          {registry.personal_profile && (
            <p className="mt-2 text-[11px] leading-4" style={{ color: "var(--accent-up-text)" }}>
              Profile: {registry.personal_profile.name} · {words(registry.personal_profile.entry_mode)} · min R:R {Number(registry.personal_profile.minimum_reward_to_risk).toFixed(2)}
            </p>
          )}
        </div>
        <div className="rounded-xl border px-3 py-2 text-right" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
          <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Overall action</div>
          <div className="mt-1 text-sm font-semibold" style={{ color: overall ? "var(--accent-up-text)" : "var(--warning-text)" }}>
            {overall ? `${FAMILY_LABELS[overall.family]} · ${overall.setup_timeframe} · ${overall.direction}` : "Wait — no confirmed entry"}
          </div>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        {registry.lanes.map((lane) => <LaneCard key={lane.timeframe} lane={lane} profile={registry.personal_profile} />)}
      </div>
      <p className="text-[11px] leading-4" style={{ color: "var(--text-secondary)" }}>
        Each family is checked independently. Opening-range and VWAP setups are intentionally intraday-only; unavailable strategies stay visible so nothing is silently omitted. JOVADO provides analysis, never automatic order placement.
      </p>
    </section>
  );
}
