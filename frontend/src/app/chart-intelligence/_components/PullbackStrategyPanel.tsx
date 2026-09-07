import type { PullbackModel } from "@/types/chart-intelligence";
import styles from "../chart-intelligence.module.css";

function price(value: number | null | undefined) {
  return value == null ? "Locked" : `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function range(lower: number, upper: number) {
  return lower === upper ? price(lower) : `${price(lower)} – ${price(upper)}`;
}

function tone(state: string) {
  if (["ENTRY_READY", "TRAIL_ON_DAILY_CLOSE"].includes(state)) return "positive";
  if (["NO_FRESH_ENTRY", "AVOID_SIDEWAYS", "REWARD_TOO_SMALL", "MISSED_ENTRY_DO_NOT_CHASE"].includes(state)) return "negative";
  return "warning";
}

function Gate({ label, passed, detail }: { label: string; passed: boolean; detail: string }) {
  return (
    <div className={styles.pullbackGate} data-passed={passed}>
      <span aria-hidden="true">{passed ? "✓" : "—"}</span>
      <div><strong>{label}</strong><small>{detail}</small></div>
    </div>
  );
}

export function PullbackStrategyPanel({ model }: { model: PullbackModel }) {
  const anchor = model.anchor;
  const sweep = model.hourly_sweep;
  const targets = model.entry_plan.targets;
  return (
    <section className={styles.pullbackPanel} aria-labelledby="pullback-style-heading" data-state={tone(model.state)}>
      <header className={styles.pullbackHeader}>
        <div>
          <p className={styles.sectionKicker}>Your trading style · pullback only</p>
          <h2 id="pullback-style-heading" className={styles.sectionTitle}>HTF support → 1H sweep → Daily trail</h2>
          <p>{model.action}</p>
        </div>
        <span className={styles.pullbackState} data-tone={tone(model.state)} role="status" aria-atomic="true">
          {model.state.replaceAll("_", " ")}
        </span>
      </header>

      <ol className={styles.pullbackFlow} aria-label="Pullback setup sequence">
        <li data-complete={model.gates.htf_uptrend.passed && model.gates.htf_support.passed}><b>1</b><span>HTF trend + support</span></li>
        <li data-complete={model.gates.fresh_1h_bullish_sweep.passed}><b>2</b><span>1H liquidity sweep</span></li>
        <li data-complete={model.entry_plan.state === "READY"}><b>3</b><span>Entry after close</span></li>
        <li data-complete={model.management_plan.state === "TRAIL_ON_DAILY_CLOSE"}><b>4</b><span>Trail after Daily close</span></li>
      </ol>

      <div className={styles.pullbackBody}>
        <div className={styles.pullbackGateGrid}>
          <Gate label="HTF uptrend" passed={model.gates.htf_uptrend.passed} detail={`Monthly ${model.gates.htf_uptrend.monthly ? "✓" : "—"} · Weekly ${model.gates.htf_uptrend.weekly ? "✓" : "—"}`} />
          <Gate label="Support anchor" passed={model.gates.htf_support.passed} detail={anchor ? `${anchor.timeframe.toUpperCase()} · ${range(anchor.lower, anchor.upper)}` : "Not at Monthly/Weekly support"} />
          <Gate label="Sideways veto" passed={model.gates.not_sideways.passed} detail={model.gates.not_sideways.passed ? `${model.gates.not_sideways.market_mode ?? "Unknown"} market` : "Range market — entry blocked"} />
          <Gate label="Fresh 1H sweep" passed={model.gates.fresh_1h_bullish_sweep.passed} detail={sweep ? `Confirmed ${new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(sweep.confirmed_at))}` : "Waiting for sell-side sweep"} />
          <Gate label="Volume" passed={model.gates.volume.passed} detail={model.gates.volume.relative_volume == null ? "Unavailable" : `${model.gates.volume.relative_volume.toFixed(2)}× Volume MA20 · need ${model.gates.volume.minimum.toFixed(1)}×`} />
          <Gate label="Reward : risk" passed={model.gates.reward_risk.passed} detail={`Minimum 1 : ${model.gates.reward_risk.minimum.toFixed(0)}`} />
        </div>

        <div className={styles.pullbackOrderCard}>
          <div><span>Entry</span><strong>{price(model.entry_plan.entry_after_1h_close)}</strong><small>Only after confirmed 1H sweep close</small></div>
          <div><span>Trade stop</span><strong>{price(model.entry_plan.trade_stop)}</strong><small>Below sweep low + ATR buffer</small></div>
          <div><span>HTF invalidation</span><strong>{price(model.entry_plan.thesis_invalidation)}</strong><small>Structural thesis level, not the tight trade stop</small></div>
          <div><span>Targets</span><strong>{targets.length ? targets.map((target) => price(target.price)).join(" / ") : "Locked"}</strong><small>{targets.length ? targets.map((target) => target.risk_reward == null ? "—" : `1:${target.risk_reward.toFixed(1)}`).join(" · ") : "Released only when entry is ready"}</small></div>
        </div>
      </div>

      <div className={styles.pullbackManagement}>
        <div><span>Daily management</span><strong>{model.management_plan.state.replaceAll("_", " ")}</strong></div>
        <p>{model.management_plan.rule}</p>
        <small>{model.existing_trade_note}</small>
      </div>
    </section>
  );
}
