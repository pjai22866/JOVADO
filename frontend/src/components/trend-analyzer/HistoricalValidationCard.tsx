import { GlassCard } from "@/components/ui/GlassCard";
import type { HistoricalLaneValidation, PaperReplayHistory } from "@/types/research-v2";

function label(value: string) {
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function price(value: unknown) {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  return Number.isFinite(n) ? n.toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 }) : "—";
}

function time(value: string) {
  return new Date(value).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" });
}

export function HistoricalValidationCard({ validations, execution }: { validations?: HistoricalLaneValidation[]; execution?: PaperReplayHistory | null }) {
  if (!validations?.length) return null;
  return (
    <GlassCard className="p-4" aria-labelledby="historical-validation-title">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em]" style={{ color: "var(--accent-up-text)" }}>Confirmed-candle audit</p>
          <h2 id="historical-validation-title" className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>Conditional stop / target check</h2>
        </div>
        <span className="text-[10px]" style={{ color: "var(--text-secondary)" }}>Entry fill and trading costs not verified</span>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {validations.map((item) => (
          <div key={item.timeframe} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
            <div className="flex items-center justify-between gap-2"><strong className="text-sm" style={{ color: "var(--text-primary)" }}>{item.timeframe}</strong><span className="text-[10px] font-bold uppercase tracking-wider" style={{ color: item.outcome === "TARGET_HIT" ? "var(--accent-up-text)" : item.outcome === "STOP_HIT" ? "var(--down-text)" : "var(--warning-text)" }}>{label(item.outcome)}</span></div>
            <p className="mt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>{item.family ? `${label(item.family)} · ${item.direction ?? "—"}` : "No released plan"}</p>
            <p className="mt-2 text-xs leading-4" style={{ color: "var(--text-secondary)" }}>{item.note}</p>
          </div>
        ))}
      </div>
      {execution && (
        <section className="mt-5 border-t pt-4" style={{ borderColor: "var(--border)" }} aria-labelledby="saved-paper-plans-title">
          <h3 id="saved-paper-plans-title" className="text-base font-semibold" style={{ color: "var(--text-primary)" }}>Saved paper plans</h3>
          <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>Simulation only · not actual trades. Plans retain their original levels across refreshes. Entry uses the first eligible supplied bar open after observation; market-data continuity and real fills are not certified.</p>
          {execution.storage === "UNAVAILABLE" ? (
            <p className="mt-3 text-sm" role="status" style={{ color: "var(--warning-text)" }}>{execution.note}</p>
          ) : execution.plans.length === 0 ? (
            <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>No selected, non-conflicting ready plan has been saved yet. Past entries are not invented.</p>
          ) : (
            <div className="mt-3 grid gap-3 lg:grid-cols-2">
              {execution.plans.map(({ release, result }) => (
                <article key={release.plan_id} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
                  <div className="flex flex-wrap justify-between gap-2 text-sm" style={{ color: "var(--text-primary)" }}>
                    <strong>{release.timeframe} · {release.direction}</strong>
                    <span>{label(result.state)}</span>
                  </div>
                  <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{label(release.family)} · saved {time(release.released_at)} IST</p>
                  <dl className="mt-3 grid grid-cols-3 gap-2 text-xs" style={{ color: "var(--text-secondary)" }}>
                    <div><dt>Planned entry</dt><dd>{price(release.plan.entry_price)}</dd></div>
                    <div><dt>Saved SL</dt><dd>{price(release.plan.buffered_stop_price)}</dd></div>
                    <div><dt>Saved target</dt><dd>{price(release.plan.target_price)}</dd></div>
                    <div><dt>Simulated entry</dt><dd>{price(result.entry_price)}</dd></div>
                    <div><dt>Simulated exit</dt><dd>{price(result.exit_price)}</dd></div>
                    <div><dt>Gross / share</dt><dd>{price(result.gross_per_share)}</dd></div>
                    <div><dt>Assumed costs / share</dt><dd>{price(result.assumed_cost_per_share)}</dd></div>
                    <div><dt>Net / share</dt><dd>{result.assumed_all_in_cost_bps === null ? "Costs not set" : price(result.net_per_share)}</dd></div>
                    <div><dt>Assumed slippage</dt><dd>{price(result.assumed_slippage_bps)} bps</dd></div>
                    <div><dt>Gross entry reward / risk</dt><dd>{price(result.entry_reward_to_risk)}</dd></div>
                  </dl>
                  <details className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
                    <summary className="cursor-pointer">Evidence and assumptions</summary>
                    <p>{result.note}</p>
                    <p>Signal confirmed: {time(release.signal_confirmed_at)} IST. Cost rate per leg: {result.assumed_all_in_cost_bps === null ? "not set" : `${price(result.assumed_all_in_cost_bps)} bps`}. No broker orders are placed.</p>
                    <p>{release.assumptions?.minimum_entry_reward_to_risk == null
                      ? "No minimum entry reward/risk was stored for this observation."
                      : `Minimum gross entry reward/risk: ${price(release.assumptions.minimum_entry_reward_to_risk)}. If reward/risk at the next open falls below this minimum, the conditional simulation cancels entry.`}</p>
                  </details>
                </article>
              ))}
            </div>
          )}
          <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{execution.note}</p>
        </section>
      )}
    </GlassCard>
  );
}
