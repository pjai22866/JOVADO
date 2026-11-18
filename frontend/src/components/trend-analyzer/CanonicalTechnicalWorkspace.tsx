import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type {
  CanonicalChartOverlays,
  CanonicalChartOverlayZone,
  CanonicalLevelZone,
  CanonicalResearchReport,
  DataStatus,
  NumericValue,
  ResearchTimeframe,
  SymbolResearchResponse,
} from "@/types/research-v2";
import type { QuicklookChartResponse, QuicklookTimeframe } from "@/types/all-index";

const TIMEFRAMES: ResearchTimeframe[] = ["M", "W", "D", "1H", "15m"];
const TIMEFRAME_LABEL: Record<ResearchTimeframe, string> = {
  M: "1M",
  W: "1W",
  D: "1D",
  "1H": "1H",
  "15m": "15m",
};

function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function numberValue(value: NumericValue | null | undefined): number | null {
  if (value === null || value === undefined) return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function formatNumber(value: NumericValue | null | undefined, digits = 2): string {
  const parsed = numberValue(value);
  return parsed === null ? "—" : parsed.toLocaleString("en-IN", { maximumFractionDigits: digits });
}

function toneForDirection(value: string | null | undefined): BadgeTone {
  if (!value) return "dim";
  if (/(BULL|UP|POSITIVE|HEALTHY|READY)/.test(value)) return "up";
  if (/(BEAR|DOWN|NEGATIVE|EXHAUSTED|REVERSAL_RISK)/.test(value)) return "down";
  if (/(WEAKENING|TRANSITION|PULLBACK|EXTENDED|MIXED|DEVELOPING)/.test(value)) return "warning";
  return "neutral";
}

function statusTone(status: DataStatus | string): BadgeTone {
  if (status === "READY" || status === "COMPLETE") return "up";
  if (status === "PARTIAL" || status === "STALE") return "warning";
  return "dim";
}

function setupTone(state: CanonicalResearchReport["trade_setup"]["state"]): BadgeTone {
  if (state === "ENTRY_READY") return "up";
  if (["BLOCKED", "INVALIDATED", "EXPIRED"].includes(state)) return "down";
  if (["ARMED", "TRIGGER_PENDING"].includes(state)) return "warning";
  return "neutral";
}

function actionForSetup(state: CanonicalResearchReport["trade_setup"]["state"]): { label: string; tone: BadgeTone } {
  if (state === "ENTRY_READY") return { label: "BUY PLAN READY", tone: "up" };
  if (["BLOCKED", "INVALIDATED", "EXPIRED"].includes(state)) return { label: "NO TRADE", tone: "down" };
  return { label: "WAIT FOR CONFIRMATION", tone: "warning" };
}

function gateTone(disposition: CanonicalResearchReport["trade_setup"]["gates"][number]["disposition"]): BadgeTone {
  if (disposition === "PASS") return "up";
  if (disposition === "WAIT") return "warning";
  if (disposition === "BLOCK") return "down";
  return "dim";
}

function formatConfirmed(value: string | null): string {
  if (!value) return "Not available";
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }).format(new Date(value));
}

function Metric({ label, value, tone }: { label: string; value: string; tone?: BadgeTone }) {
  const color = tone === "up"
    ? "var(--accent-up-text)"
    : tone === "down"
      ? "var(--down-text)"
      : tone === "warning"
        ? "var(--warning-text)"
        : "var(--text-primary)";
  return (
    <div className="min-w-0">
      <p className="text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>
        {label}
      </p>
      <p
        className="mt-0.5 min-w-0 text-xs font-medium leading-5"
        style={{ color, overflowWrap: "anywhere" }}
        title={value}
      >
        {value}
      </p>
    </div>
  );
}

function LevelLine({ label, zone }: { label: string; zone: CanonicalLevelZone | null }) {
  if (!zone) {
    return <Metric label={label} value="Not established" />;
  }
  return (
    <div>
      <p className="text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>
        {label}
      </p>
      <p className="mt-0.5 text-xs font-semibold tabular-nums" style={{ color: zone.current_role === "SUPPORT" ? "var(--accent-up-text)" : "var(--down-text)" }}>
        ₹{formatNumber(zone.lower)}–₹{formatNumber(zone.upper)}
      </p>
      <p className="mt-0.5 text-[10px]" style={{ color: "var(--text-secondary)" }}>
        {TIMEFRAME_LABEL[zone.timeframe]} · {humanize(zone.hierarchy)} · {humanize(zone.lifecycle)}
      </p>
      <details className="mt-2 text-[10px]" style={{ color: "var(--text-secondary)" }}>
        <summary className="cursor-pointer font-semibold" style={{ color: "var(--accent-up-text)" }}>Why this level?</summary>
        <div className="mt-2 space-y-1 leading-4">
          <p>Sources: {zone.sources?.length ?? 0} · Confluence: {zone.confluence_timeframes.length ? zone.confluence_timeframes.map((timeframe) => TIMEFRAME_LABEL[timeframe]).join(", ") : "same timeframe"}</p>
          <p>Reactions: {zone.strong_reactions} strong · {zone.valid_reactions ?? zone.independent_reactions} valid · {zone.weak_reactions ?? 0} weak · {zone.failed_reactions ?? 0} failed</p>
          <p>Invalid below/above: ₹{formatNumber(zone.invalidation_close ?? zone.breakout_acceptance_close)} · Break acceptance: ₹{formatNumber(zone.breakout_acceptance_close ?? zone.invalidation_close)}</p>
          {zone.weakening_evidence?.length ? <p style={{ color: "var(--warning-text)" }}>Caution: {zone.weakening_evidence[0]}</p> : null}
        </div>
      </details>
    </div>
  );
}

function timeframeSetup(
  trendState: string | null | undefined,
  support: CanonicalLevelZone | null,
  resistance: CanonicalLevelZone | null,
): { primary: string; primaryZone: CanonicalLevelZone | null; alternative: string | null; alternativeZone: CanonicalLevelZone | null; action: string } {
  const bullish = Boolean(trendState && /(BULL|UP|POSITIVE)/.test(trendState));
  const bearish = Boolean(trendState && /(BEAR|DOWN|NEGATIVE)/.test(trendState));
  if (bullish && support) return { primary: "Pullback buy", primaryZone: support, alternative: resistance ? "Resistance rejection — watch only" : null, alternativeZone: resistance, action: "Trade with trend" };
  if (bearish && resistance) return { primary: "Pullback sell / short", primaryZone: resistance, alternative: support ? "Support reclaim — reversal watch" : null, alternativeZone: support, action: "Trade with trend" };
  if (support && resistance) return { primary: "Range-bound — wait for confirmation", primaryZone: support, alternative: "Breakout / breakdown watch", alternativeZone: resistance, action: "Do not chase" };
  return { primary: "No actionable setup", primaryZone: support ?? resistance, alternative: null, alternativeZone: null, action: "Wait" };
}

function SetupMap({ setup, support, resistance }: { setup: ReturnType<typeof timeframeSetup>; support: CanonicalLevelZone | null; resistance: CanonicalLevelZone | null }) {
  const primary = setup.primaryZone;
  const invalidation = primary?.current_role === "SUPPORT" ? (primary.invalidation_close ?? primary.lower) : (primary?.upper ?? null);
  const trigger = primary?.current_role === "SUPPORT" ? (resistance?.breakout_acceptance_close ?? resistance?.upper ?? null) : (support?.invalidation_close ?? support?.lower ?? null);
  return (
    <div className="rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--accent-up-text)" }}>Trade map</p>
        <span className="text-[10px] font-semibold" style={{ color: setup.primary === "No actionable setup" ? "var(--warning-text)" : "var(--text-secondary)" }}>{setup.action}</span>
      </div>
      <p className="mt-2 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{setup.primary}</p>
      {primary && (
        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
          <Metric label={primary.current_role === "SUPPORT" ? "Buying range" : "Sell / short range"} value={`₹${formatNumber(primary.lower)}–₹${formatNumber(primary.upper)}`} tone={primary.current_role === "SUPPORT" ? "up" : "down"} />
          <Metric label={primary.current_role === "SUPPORT" ? "Invalid if close below" : "Invalid if close above"} value={invalidation === null ? "—" : `₹${formatNumber(invalidation)}`} tone="down" />
          <Metric label={primary.current_role === "SUPPORT" ? "Confirm above" : "Confirm below"} value={trigger === null ? "Wait" : `₹${formatNumber(trigger)}`} tone="up" />
        </div>
      )}
      {setup.alternative && (
        <details className="mt-3 border-t pt-2" style={{ borderColor: "var(--border)" }}>
          <summary className="cursor-pointer text-[11px] font-semibold" style={{ color: "var(--text-secondary)" }}>Alternative setup</summary>
          <p className="mt-2 text-xs" style={{ color: "var(--text-primary)" }}>{setup.alternative}</p>
          {setup.alternativeZone && <p className="mt-1 text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>Zone ₹{formatNumber(setup.alternativeZone.lower)}–₹{formatNumber(setup.alternativeZone.upper)}</p>}
        </details>
      )}
    </div>
  );
}

export function CanonicalTopDownBanner({ report }: { report: CanonicalResearchReport }) {
  const trend = report.reports.trend.multi_timeframe;
  const levels = report.reports.support_resistance;
  const action = actionForSetup(report.trade_setup.state);
  const nextConfirmation = report.trade_setup.pending_confirmations?.[0] ?? report.trade_setup.blockers?.[0] ?? report.trade_setup.reason ?? "No additional confirmation required.";
  return (
    <GlassCard>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={toneForDirection(trend.bias)}>{humanize(trend.bias)}</Badge>
          <Badge tone={statusTone(report.core_status)}>{humanize(report.core_status)}</Badge>
          <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
            Confirmed-candle analysis · {humanize(report.market_session_state)} session
          </span>
        </div>
        <span className="text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>
          Data through {report.exchange_session_date}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 rounded-xl border p-3 sm:grid-cols-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
        <Metric label="Action" value={action.label} tone={action.tone} />
        <Metric label="Preferred timeframe" value={trend.confirmation_timeframe ?? trend.anchor_timeframe ?? "—"} />
        <Metric label="Next confirmation" value={nextConfirmation} />
        <Metric label="Data through" value={report.exchange_session_date} />
      </div>

      <details className="mt-3 rounded-xl border px-3 py-2" style={{ borderColor: "var(--border)" }}>
        <summary className="cursor-pointer text-xs font-semibold" style={{ color: "var(--text-primary)" }}>Technical context</summary>
        <div className="mt-3 grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-6">
          <Metric label="Higher-timeframe bias" value={humanize(trend.bias)} tone={toneForDirection(trend.bias)} />
          <Metric label="Context" value={humanize(trend.context)} tone={toneForDirection(trend.context)} />
          <Metric label="Analysis scope" value={humanize(trend.bias_scope)} />
          <Metric label="Anchor / confirm" value={`${trend.anchor_timeframe ?? "—"} / ${trend.confirmation_timeframe ?? "—"}`} />
          <Metric label="Confirmed spot" value={levels.spot === null ? "—" : `₹${formatNumber(levels.spot)}`} />
          <Metric label="Setup status" value={humanize(report.trade_setup.state)} tone={setupTone(report.trade_setup.state)} />
        </div>
        <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{trend.summary}</p>
      </details>
    </GlassCard>
  );
}

export function CanonicalLevelSummary({ report }: { report: CanonicalResearchReport }) {
  const selected = report.reports.support_resistance.selected;
  return (
    <GlassCard>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-[family-name:var(--font-heading)] text-base font-semibold" style={{ color: "var(--text-primary)" }}>
            Decision levels
          </h2>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            Canonical zones selected from the same multi-timeframe snapshot.
          </p>
        </div>
        <Badge tone={selected.currently_testing.length ? "warning" : "neutral"}>
          {selected.currently_testing.length ? `${selected.currently_testing.length} zone testing` : "Between zones"}
        </Badge>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-4 lg:grid-cols-6">
        <LevelLine label="Nearest support" zone={selected.nearest_support} />
        <LevelLine label="Nearest resistance" zone={selected.nearest_resistance} />
        <LevelLine label="Strongest support" zone={selected.strongest_support} />
        <LevelLine label="Strongest resistance" zone={selected.strongest_resistance} />
        <LevelLine label="Major support" zone={selected.major_support} />
        <LevelLine label="Major resistance" zone={selected.major_resistance} />
      </div>
    </GlassCard>
  );
}

export function CanonicalSetupPanel({ report }: { report: CanonicalResearchReport }) {
  const setup = report.trade_setup;
  // During a rolling local restart the browser can briefly receive the
  // previous LOCKED contract from the still-running API. Keep that transition
  // visible and non-crashing until the new backend process is ready.
  const support = setup.support_zone ?? null;
  const trigger = setup.trigger ?? null;
  const entry = setup.entry ?? {
    route: "NONE" as const,
    entry_price: null,
    buffered_stop_price: null,
    target_price: null,
    reward_to_risk: null,
  };
  const blockers = setup.blockers ?? [];
  const pendingConfirmations = setup.pending_confirmations ?? [];
  const gates = setup.gates ?? [];
  const entryReady = setup.entry_ready ?? false;
  const nextItems = blockers.length ? blockers : pendingConfirmations;

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>
            Primary pullback setup · hard-gated · no score
          </p>
          <h2 className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            HTF support → 1H sweep/reclaim → 15m entry
          </h2>
          <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{setup.headline ?? setup.reason}</p>
        </div>
        <Badge tone={setupTone(setup.state)}>{humanize(setup.state)}</Badge>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-8">
        <Metric label="HTF support" value={support ? `₹${formatNumber(support.lower)}–₹${formatNumber(support.upper)}` : "Not established"} tone={support ? "up" : "dim"} />
        <Metric label="Invalid below" value={support ? `₹${formatNumber(support.invalidation_close)}` : "—"} tone="down" />
        <Metric label="1H sweep" value={trigger ? `₹${formatNumber(trigger.swept_boundary)}` : "Waiting"} tone={trigger ? "up" : "warning"} />
        <Metric label="Trigger high" value={trigger ? `₹${formatNumber(trigger.trigger_high)}` : "Waiting"} />
        <Metric label="Entry route" value={humanize(entry.route)} tone={entry.route === "NONE" ? "warning" : "up"} />
        <Metric label="Entry / SL" value={entryReady ? `₹${formatNumber(entry.entry_price)} / ₹${formatNumber(entry.buffered_stop_price)}` : "Locked"} />
        <Metric label="Target" value={entryReady ? `₹${formatNumber(entry.target_price)}` : "Locked"} />
        <Metric label="Reward : risk" value={entryReady ? `1 : ${formatNumber(entry.reward_to_risk, 2)}` : "Locked"} tone={entryReady ? "up" : "dim"} />
      </div>

      <div className="mt-5 grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {gates.map((gate) => (
          <div key={gate.name} className="rounded-xl border px-3 py-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
            <div className="flex items-center justify-between gap-2">
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>{humanize(gate.name)}</p>
              <Badge tone={gateTone(gate.disposition)}>{humanize(gate.disposition)}</Badge>
            </div>
            <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-primary)" }}>{gate.headline}</p>
          </div>
        ))}
      </div>

      <div className="mt-4 rounded-xl border px-4 py-3" style={{ borderColor: blockers.length ? "var(--down)" : "var(--border)", backgroundColor: "var(--bg)" }}>
        <p className="text-[10px] font-semibold uppercase tracking-[0.12em]" style={{ color: blockers.length ? "var(--down-text)" : "var(--warning-text)" }}>
          {blockers.length ? "Why this trade is blocked" : entryReady ? "Confirmed plan" : "What must happen next"}
        </p>
        {entryReady ? (
          <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            {setup.reason} Entry guidance is analysis only; TradON does not place an order automatically.
          </p>
        ) : nextItems.length ? (
          <ul className="mt-2 space-y-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            {nextItems.map((item) => <li key={item}>• {item}</li>)}
          </ul>
        ) : (
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{setup.reason}</p>
        )}
      </div>
    </GlassCard>
  );
}

export function PossibleSetupGuidance({ report }: { report: CanonicalResearchReport }) {
  const registry = report.strategy_registry;
  if (!registry) return null;
  const spot = numberValue(report.reports.support_resistance.spot);
  const selected = report.reports.support_resistance.selected;
  const support = selected.nearest_support;
  const resistance = selected.nearest_resistance;
  const candidates = registry.lanes.flatMap((lane) => lane.candidates.map((candidate) => ({ lane, candidate })))
    .filter(({ candidate }) => ["ARMED", "TRIGGER_PENDING", "WATCH"].includes(candidate.state))
    .slice(0, 3);
  if (!candidates.length) return null;
  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--warning-text)" }}>Conditional plan · not an entry signal</p>
          <h2 className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>Possible next setup</h2>
          <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>No trade remains the current action. Expand a setup below to see what must happen before a trade can be reconsidered.</p>
        </div>
        <span className="rounded-full border px-3 py-1 text-[10px] font-bold uppercase tracking-wider" style={{ color: "var(--warning-text)", borderColor: "var(--warning-text)" }}>{spot === null ? "Spot unavailable" : `Spot ₹${formatNumber(spot)}`}</span>
      </div>
      <div className="mt-4 space-y-2">
        {candidates.map(({ lane, candidate }) => {
          const bullish = candidate.direction === "LONG";
          const trigger = bullish ? (resistance?.breakout_acceptance_close ?? resistance?.upper) : (support?.invalidation_close ?? support?.lower);
          const invalid = bullish ? (support?.invalidation_close ?? support?.lower) : (resistance?.breakout_acceptance_close ?? resistance?.upper);
          return (
            <details key={`${lane.timeframe}-${candidate.candidate_id}`} className="rounded-xl border px-3 py-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
              <summary className="cursor-pointer list-none text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{humanize(candidate.family)} · {lane.timeframe} · {humanize(candidate.state)}</summary>
              <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <Metric label="Bias" value={humanize(candidate.direction)} tone={toneForDirection(candidate.direction)} />
                <Metric label="Trigger above / below" value={trigger === undefined || trigger === null ? "Not established" : `₹${formatNumber(trigger)}`} tone="warning" />
                <Metric label="Invalid below / above" value={invalid === undefined || invalid === null ? "Not established" : `₹${formatNumber(invalid)}`} tone="down" />
                <Metric label="Confirmation" value={candidate.pending_confirmations[0] ?? candidate.blockers[0] ?? candidate.reason} />
              </div>
              <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{candidate.reason} Wait for a confirmed candle on {candidate.confirmation_timeframe}; do not enter while the setup is only armed.</p>
            </details>
          );
        })}
      </div>
    </GlassCard>
  );
}

export function CanonicalTechnicalGrid({ report }: { report: CanonicalResearchReport }) {
  const trendByTf = new Map(report.reports.trend.timeframes.map((item) => [item.timeframe, item]));
  const rsiByTf = new Map(report.reports.rsi_momentum.timeframes.map((item) => [item.timeframe, item]));
  const velocityByTf = new Map(report.reports.velocity.timeframes.map((item) => [item.timeframe, item]));
  const structureByTf = new Map(report.reports.market_structure.timeframes.map((item) => [item.timeframe, item]));
  const riskByTf = new Map(report.reports.volatility_risk.timeframes.map((item) => [item.timeframe, item]));
  const levelByTf = new Map(report.reports.support_resistance.timeframes.map((item) => [item.timeframe, item]));
  const coverageByTf = new Map(report.timeframe_coverage.map((item) => [item.timeframe, item]));

  return (
    <section aria-labelledby="timeframe-analysis-title">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 id="timeframe-analysis-title" className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Multi-timeframe technical reading
          </h2>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            M → W → D → 1H → 15m. Developing candles are shown as context and never overwrite confirmed analysis.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {TIMEFRAMES.map((timeframe) => {
          const trend = trendByTf.get(timeframe);
          const rsi = rsiByTf.get(timeframe);
          const velocity = velocityByTf.get(timeframe);
          const structure = structureByTf.get(timeframe);
          const risk = riskByTf.get(timeframe);
          const levels = levelByTf.get(timeframe);
          const coverage = coverageByTf.get(timeframe);
          const support = levels?.zones
            .filter((zone) => zone.current_role === "SUPPORT" && !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle))
            .sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))[0] ?? null;
          const resistance = levels?.zones
            .filter((zone) => zone.current_role === "RESISTANCE" && !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle))
            .sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))[0] ?? null;
          const setup = timeframeSetup(trend?.state, support, resistance);
          const unavailableReason = trend?.reason ?? rsi?.reason ?? velocity?.reason ?? structure?.reason ?? levels?.reason;

          return (
            <GlassCard key={timeframe} className="p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-[family-name:var(--font-heading)] text-base font-semibold" style={{ color: "var(--text-primary)" }}>
                  {TIMEFRAME_LABEL[timeframe]}
                </h3>
                <Badge tone={statusTone(coverage?.status ?? "UNAVAILABLE")}>{humanize(coverage?.status ?? "UNAVAILABLE")}</Badge>
              </div>

              {trend?.status === "READY" ? (
                <div className="mt-3 space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <Metric label="Trend" value={humanize(trend.state)} tone={toneForDirection(trend.state)} />
                    <Metric label="Health" value={humanize(trend.health?.state)} tone={toneForDirection(trend.health?.state)} />
                    <Metric label="Phase" value={humanize(trend.phase)} tone={toneForDirection(trend.phase)} />
                    <Metric label="Strength" value={humanize(trend.strength)} tone={toneForDirection(trend.strength)} />
                    <Metric label="RSI 14" value={formatNumber(rsi?.rsi14, 1)} tone={numberValue(rsi?.rsi14) !== null && numberValue(rsi?.rsi14)! >= 60 ? "up" : numberValue(rsi?.rsi14) !== null && numberValue(rsi?.rsi14)! <= 40 ? "down" : "neutral"} />
                    <Metric label="RSI wave" value={humanize(rsi?.wave?.character)} />
                    <Metric label="Velocity" value={`${humanize(velocity?.direction)} · ${humanize(velocity?.pace)}`} tone={toneForDirection(velocity?.direction)} />
                    <Metric label="Path" value={humanize(velocity?.path_quality)} />
                    <Metric label="External" value={humanize(structure?.external?.state)} tone={toneForDirection(structure?.external?.state)} />
                    <Metric label="Internal" value={humanize(structure?.internal?.state)} tone={toneForDirection(structure?.internal?.state)} />
                    <Metric label="ATR %" value={formatNumber(risk?.atr_percent, 2)} />
                    <Metric label="Range" value={humanize(risk?.range_state)} />
                  </div>
                  <div className="border-t pt-3" style={{ borderColor: "var(--border)" }}>
                    <div className="grid grid-cols-2 gap-3">
                      <LevelLine label="Buying zone" zone={support} />
                      <LevelLine label="Resistance" zone={resistance} />
                    </div>
                  </div>
                  <SetupMap setup={setup} support={support} resistance={resistance} />
                </div>
              ) : (
                <p className="mt-4 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
                  {unavailableReason ?? "This timeframe does not yet have enough confirmed history."}
                </p>
              )}

              <div className="mt-4 border-t pt-3" style={{ borderColor: "var(--border)" }}>
                <p className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
                  {coverage?.confirmed_candles ?? 0} confirmed candles
                </p>
                <p className="mt-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
                  Through {formatConfirmed(coverage?.confirmed_through ?? null)}
                </p>
                {coverage?.has_developing_candle && (
                  <p className="mt-2 text-[10px]" style={{ color: "var(--warning-text)" }}>
                    Live pulse forming{coverage.developing_completion_ratio !== null ? ` · ${Math.round(Number(coverage.developing_completion_ratio) * 100)}%` : ""}
                  </p>
                )}
              </div>
            </GlassCard>
          );
        })}
      </div>
    </section>
  );
}

export function CanonicalCoveragePanel({ report }: { report: CanonicalResearchReport }) {
  return (
    <details className="rounded-2xl border px-5 py-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <summary className="cursor-pointer text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
        Engine and data coverage
      </summary>
      <p className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>
        Optional provider data is clearly marked instead of being estimated or invented.
      </p>
      <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {report.sections.map((section) => (
          <div key={section.name} className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)" }}>
            <div className="min-w-0">
              <p className="truncate text-xs font-medium" style={{ color: "var(--text-primary)" }}>{humanize(section.name)}</p>
              <p className="truncate text-[10px]" style={{ color: "var(--text-secondary)" }}>{section.reason ?? section.engine_version}</p>
            </div>
            <Badge tone={statusTone(section.coverage)}>{humanize(section.coverage)}</Badge>
          </div>
        ))}
      </div>
      <div className="mt-4 rounded-lg border px-3 py-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
        <p className="text-xs font-semibold" style={{ color: setupTone(report.trade_setup.state) === "up" ? "var(--accent-up-text)" : "var(--warning-text)" }}>
          Setup engine · {humanize(report.trade_setup.state)}
        </p>
        <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{report.trade_setup.reason}</p>
      </div>
    </details>
  );
}

export function canonicalChartLevels(report: CanonicalResearchReport) {
  const keyMap: Record<ResearchTimeframe, "1m" | "1w" | "1d" | "1h" | "15m"> = {
    M: "1m",
    W: "1w",
    D: "1d",
    "1H": "1h",
    "15m": "15m",
  };
  const result: Partial<Record<"1m" | "1w" | "1d" | "1h" | "15m", { support: { price: number; confluent: boolean }[]; resistance: { price: number; confluent: boolean }[] }>> = {};
  const quality = (zone: CanonicalLevelZone) => {
    const hierarchy = zone.hierarchy === "HTF_MAJOR" ? 300 : zone.hierarchy === "TIMEFRAME_MAJOR" ? 200 : 100;
    return hierarchy + (zone.strong_reactions * 20) + (zone.independent_reactions * 5) + (zone.confluence_timeframes.length * 15);
  };
  const selectForChart = (zones: CanonicalLevelZone[], role: "SUPPORT" | "RESISTANCE") => {
    const candidates = zones.filter((zone) => zone.current_role === role);
    if (!candidates.length) return [];
    const nearest = [...candidates].sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))[0];
    const strongest = [...candidates].sort((a, b) => quality(b) - quality(a))[0];
    const major = [...candidates]
      .filter((zone) => zone.hierarchy !== "TACTICAL")
      .sort((a, b) => quality(b) - quality(a))[0];
    return [...new Map([nearest, strongest, major].filter(Boolean).map((zone) => [zone.zone_id, zone])).values()];
  };
  for (const frame of report.reports.support_resistance.timeframes) {
    const active = frame.zones.filter((zone) => !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle));
    result[keyMap[frame.timeframe]] = {
      support: selectForChart(active, "SUPPORT").map((zone) => ({ price: Number(zone.center), confluent: zone.confluence_timeframes.length > 1 })),
      resistance: selectForChart(active, "RESISTANCE").map((zone) => ({ price: Number(zone.center), confluent: zone.confluence_timeframes.length > 1 })),
    };
  }
  return result;
}

export function canonicalChartData(response: SymbolResearchResponse): Partial<Record<QuicklookTimeframe, QuicklookChartResponse>> {
  const keyMap: Record<ResearchTimeframe, QuicklookTimeframe> = {
    M: "1m",
    W: "1w",
    D: "1d",
    "1H": "1h",
    "15m": "15m",
  };
  const result: Partial<Record<QuicklookTimeframe, QuicklookChartResponse>> = {};
  for (const frame of response.charts) {
    result[keyMap[frame.timeframe]] = {
      available: frame.available,
      reason: frame.available ? undefined : "not_available",
      source: "upstox_live",
      bars: frame.bars.map((bar) => ({
        date: bar.date,
        open: Number(bar.open),
        high: Number(bar.high),
        low: Number(bar.low),
        close: Number(bar.close),
        volume: bar.volume,
      })),
    };
  }
  return result;
}

function latestZone<T extends { confirmed_at: string }>(items: T[]): T | null {
  return [...items].sort((a, b) => new Date(b.confirmed_at).getTime() - new Date(a.confirmed_at).getTime())[0] ?? null;
}

/**
 * Keep the chart intentionally quiet: one latest valid zone per structural
 * layer and timeframe. The complete evidence remains available in the report
 * cards below; these are only optional visual context layers.
 */
export function canonicalChartOverlays(report: CanonicalResearchReport): Partial<Record<QuicklookTimeframe, CanonicalChartOverlays>> {
  const keyMap: Record<ResearchTimeframe, QuicklookTimeframe> = {
    M: "1m",
    W: "1w",
    D: "1d",
    "1H": "1h",
    "15m": "15m",
  };
  const result: Partial<Record<QuicklookTimeframe, CanonicalChartOverlays>> = {};
  const inactiveOrderBlocks = new Set(["INVALIDATED"]);
  const inactiveGaps = new Set(["FILLED", "INVERTED"]);
  const inactivePools = new Set(["EXPIRED_NO_RECLAIM"]);

  for (const timeframe of Object.keys(keyMap) as ResearchTimeframe[]) {
    const blockFrame = report.reports.order_blocks.timeframes.find((item) => item.timeframe === timeframe);
    const gapFrame = report.reports.fair_value_gaps.timeframes.find((item) => item.timeframe === timeframe);
    const liquidityFrame = report.reports.liquidity.timeframes.find((item) => item.timeframe === timeframe);

    const block = latestZone((blockFrame?.blocks ?? []).filter((item) => !inactiveOrderBlocks.has(item.lifecycle)));
    const gap = latestZone((gapFrame?.gaps ?? []).filter((item) => !inactiveGaps.has(item.lifecycle)));
    const pool = latestZone(
      (liquidityFrame?.pools ?? []).filter((item) => !inactivePools.has(item.lifecycle)),
    );

    const toZone = (lower: NumericValue, upper: NumericValue, center: NumericValue, label: string, lifecycle: string): CanonicalChartOverlayZone => ({
      lower,
      upper,
      center,
      label,
      lifecycle,
    });

    result[keyMap[timeframe]] = {
      order_blocks: block
        ? [toZone(block.full_lower, block.full_upper, block.midpoint, `OB · ${block.direction} · ${block.validation}`, block.lifecycle)]
        : [],
      fair_value_gaps: gap
        ? [toZone(gap.lower, gap.upper, gap.midpoint, `FVG · ${gap.direction}`, gap.lifecycle)]
        : [],
      liquidity: pool
        ? [toZone(pool.lower, pool.upper, pool.reference_price, `Liquidity · ${pool.event?.lifecycle ?? pool.lifecycle}`, pool.event?.swept_at ?? pool.lifecycle)]
        : [],
    };
  }
  return result;
}
