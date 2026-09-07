"use client";

import type {
  LevelTimeframe,
  LiquiditySweepEvent,
  MarketPlaybook,
  OrderBlockPlanZone,
  TimeframeOrderBlockPlan,
} from "@/types/chart-intelligence";
import styles from "../chart-intelligence.module.css";

const ROUTE_LABELS: Record<NonNullable<TimeframeOrderBlockPlan["recommended_route"]>, string> = {
  ENTRY_READY: "Entry ready",
  WAIT_FOR_ACCEPTANCE: "Breakout candidate · wait for close",
  WAIT_FOR_RETEST: "Accepted · wait for retest",
  WAIT_FOR_TRIGGER: "Retest held · wait for trigger",
  FAILED_BREAKOUT: "Failed acceptance · stand aside",
  PULLBACK_TO_DEMAND_OB: "Pullback to demand OB",
  WAIT_FOR_STRUCTURE: "Wait for structure",
};

const TIMEFRAME_LABELS: Record<LevelTimeframe, string> = {
  "1m": "1M",
  "1w": "1W",
  "1d": "1D",
  "1h": "1H",
  "15m": "15m",
};

function price(value: number | null | undefined) {
  return value == null ? "—" : `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function zoneRange(zone: Pick<OrderBlockPlanZone, "low" | "high"> | null | undefined) {
  return zone ? `${price(zone.low)} – ${price(zone.high)}` : "No active zone";
}

function simpleRange(zone: { lower: number; upper: number } | null | undefined) {
  return zone ? `${price(zone.lower)} – ${price(zone.upper)}` : "Pending";
}

function exactDate(value: string | null | undefined) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).format(new Date(value));
}

function phaseStep(phase: TimeframeOrderBlockPlan["breakout_phase"]) {
  if (phase === "ENTRY_READY") return 5;
  if (phase === "RETEST_HELD") return 4;
  if (phase === "ACCEPTED") return 3;
  if (phase === "CANDIDATE" || phase === "FAILED_ACCEPTANCE") return 2;
  return 1;
}

function lifecycleTone(value: string) {
  if (value === "INVALIDATED") return "negative";
  if (["ACTIVE", "FRESH"].includes(value)) return "positive";
  return "warning";
}

function ObCard({
  title,
  zone,
  role,
  confluence,
}: {
  title: string;
  zone: OrderBlockPlanZone | null;
  role: "origin" | "demand" | "deep" | "supply";
  confluence?: boolean;
}) {
  return (
    <article className={styles.orderBlockCard} data-role={role}>
      <div className={styles.orderBlockCardHeader}>
        <span>{title}</span>
        {zone && <small data-tone={lifecycleTone(zone.lifecycle)}>{zone.lifecycle}</small>}
      </div>
      <strong>{zoneRange(zone)}</strong>
      {!zone ? (
        <p>No active order block qualifies for this role.</p>
      ) : (
        <>
          <p>{TIMEFRAME_LABELS[zone.source_timeframe]} · {zone.source_event.type.toUpperCase()} confirmed {exactDate(zone.source_event.confirmed_at)}</p>
          <dl>
            <div><dt>Origin candle</dt><dd>{exactDate(zone.origin_at)}</dd></div>
            <div><dt>{role === "supply" ? "First rejection" : "First reaction"}</dt><dd>{price(zone.first_reaction_level)}</dd></div>
            <div><dt>50% decision</dt><dd>{price(zone.decision_level)}</dd></div>
            <div><dt>Invalid after close</dt><dd>{price(zone.invalidation_level)}</dd></div>
          </dl>
          <footer>
            <span>{zone.distance_atr == null ? "" : `${zone.distance_atr.toFixed(2)} ATR away · `}{zone.retest_count ? `${zone.retest_count} closed-candle retest${zone.retest_count === 1 ? "" : "s"}` : "Untested / fresh"}</span>
            {confluence && <b>Level confluence</b>}
          </footer>
        </>
      )}
    </article>
  );
}

export function MarketPlaybookPanel({
  symbol,
  selectedTimeframe,
  playbook,
  onOpenLiquidityEvent,
}: {
  symbol: string;
  selectedTimeframe: LevelTimeframe;
  playbook: MarketPlaybook;
  onOpenLiquidityEvent: (timeframe: LevelTimeframe, event: LiquiditySweepEvent) => void;
}) {
  const plan = playbook.order_block_map[selectedTimeframe];
  const liquidity = playbook.liquidity_event_map[selectedTimeframe];
  const currentStep = phaseStep(plan?.breakout_phase);
  const routeLabel = plan?.recommended_route ? ROUTE_LABELS[plan.recommended_route] : "Unavailable";

  return (
    <section className={styles.marketPlaybookPanel} aria-labelledby="market-playbook-heading">
      <div className={styles.marketPlaybookHeader}>
        <div>
          <p className={styles.sectionKicker}>Market phase · order blocks · liquidity</p>
          <h2 id="market-playbook-heading" className={styles.sectionTitle}>{symbol} market playbook</h2>
          <p>{plan?.route_detail ?? "This timeframe does not have enough confirmed structure."}</p>
        </div>
        <div className={styles.playbookState}>
          <span>{TIMEFRAME_LABELS[selectedTimeframe]}</span>
          <strong>{routeLabel}</strong>
          <small>{playbook.market_mode.replaceAll("_", " ")} market</small>
        </div>
      </div>

      <ol className={styles.phaseRail} aria-label="Trade setup progress">
        {["Structure mapped", "Breakout candidate", "Acceptance close", "Retest held", "Entry released"].map((label, index) => {
          const step = index + 1;
          return <li key={label} data-state={step < currentStep ? "complete" : step === currentStep ? "current" : "pending"}><span>{step}</span><strong>{label}</strong></li>;
        })}
      </ol>

      <div className={styles.playbookRouteGrid}>
        <article className={styles.routeSummaryCard}>
          <div><span>Selected route</span><strong>{routeLabel}</strong></div>
          <dl>
            <div><dt>Acceptance level</dt><dd>{price(plan?.breakout_level)}</dd></div>
            <div><dt>Primary breakout retest</dt><dd>{simpleRange(plan?.breakout_retest_zone)}</dd></div>
            <div><dt>Phase</dt><dd>{plan?.breakout_phase?.replaceAll("_", " ") ?? "—"}</dd></div>
            <div><dt>Required evidence</dt><dd>Closed bullish trigger + volume expansion</dd></div>
            <div><dt>Risk rule</dt><dd>Stop unlocks after retest swing; use 0.15 ATR buffer</dd></div>
          </dl>
          <p><strong>Do not chase the breakout.</strong> {plan?.breakout_phase === "CANDIDATE" ? "The acceptance close has not happened on this timeframe." : "A level alone is not an entry."} Wait for the next required closed-candle gate.</p>
        </article>
        <div className={styles.orderBlockGrid}>
          <ObCard title={plan?.breakout_origin?.lifecycle === "INVALIDATED" ? "Historical breakout origin OB" : "Breakout origin OB"} zone={plan?.breakout_origin ?? null} role="origin" />
          <ObCard title="Nearby continuation demand" zone={plan?.retest_demand ?? null} role="demand" confluence={plan?.demand_sr_confluence} />
          <ObCard title="Deep HTF structural support" zone={plan?.deep_htf_demand ?? null} role="deep" />
          <ObCard title="Nearest HTF supply OB" zone={plan?.nearest_htf_supply ?? null} role="supply" confluence={plan?.supply_sr_confluence} />
        </div>
      </div>

      <div className={styles.liquiditySection}>
        <div className={styles.liquidityHeading}>
          <div><h3>Liquidity sweep history</h3><p>Exact sweep, confirmation and invalidation dates—no “bars ago” ambiguity.</p></div>
          <span>{liquidity?.active_count ?? 0} active</span>
        </div>
        {!liquidity?.events.length ? (
          <p className={styles.playbookEmpty}>No confirmed liquidity sweep is available on {TIMEFRAME_LABELS[selectedTimeframe]}.</p>
        ) : (
          <div className={styles.liquidityEventGrid}>
            {liquidity.events.map((event) => (
              <article key={`${event.side}-${event.sweep_at}`} className={styles.liquidityEventCard} data-direction={event.direction}>
                <div>
                  <span>{event.direction} {event.side} sweep</span>
                  <small data-tone={lifecycleTone(event.lifecycle)}>{event.lifecycle}</small>
                </div>
                <strong>{price(event.ref_price)} liquidity level</strong>
                <p>{event.is_equal_pool ? "Equal-high / equal-low pool" : "Single swing liquidity"} · {price(event.penetration)} penetration ({event.penetration_pct.toFixed(2)}%)</p>
                <ol>
                  <li><span>Sweep</span><b>{exactDate(event.sweep_at)}</b></li>
                  <li><span>Confirmed</span><b>{exactDate(event.confirmed_at)}</b></li>
                  <li><span>Invalidated</span><b>{exactDate(event.invalidated_at)}</b></li>
                </ol>
                <dl>
                  <div><dt>O</dt><dd>{price(event.sweep_candle.open)}</dd></div>
                  <div><dt>H</dt><dd>{price(event.sweep_candle.high)}</dd></div>
                  <div><dt>L</dt><dd>{price(event.sweep_candle.low)}</dd></div>
                  <div><dt>C</dt><dd>{price(event.sweep_candle.close)}</dd></div>
                  <div><dt>Vol</dt><dd>{event.sweep_candle.volume?.toLocaleString("en-IN") ?? "—"}</dd></div>
                </dl>
                <button type="button" onClick={() => onOpenLiquidityEvent(selectedTimeframe, event)}>Open chart at {exactDate(event.sweep_at).split(",")[0]}</button>
              </article>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
