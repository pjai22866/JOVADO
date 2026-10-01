import type { CanonicalResearchReport, NumericValue } from "@/types/research-v2";

function price(value: NumericValue | null | undefined) {
  if (value === null || value === undefined) return "Locked";
  return `₹${Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function label(value: string) {
  return value.toLowerCase().replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function ResearchTradeSetupPanel({ report }: { report?: CanonicalResearchReport }) {
  const setup = report?.trade_setup;
  const registry = report?.strategy_registry;
  const support = setup?.support_zone;
  const fields = [
    ["HTF support", support ? `${price(support.lower)}–${price(support.upper)}` : "Not established"],
    ["1H trigger high", setup?.trigger ? price(setup.trigger.trigger_high) : "Waiting"],
    ["Entry", setup?.entry_ready ? price(setup.entry.entry_price) : "Locked"],
    ["Invalidation / SL", setup?.entry_ready ? price(setup.entry.buffered_stop_price) : support ? price(support.invalidation_close) : "Locked"],
    ["Target", setup?.entry_ready ? price(setup.entry.target_price) : "Locked"],
    ["Reward : risk", setup?.entry_ready ? `1 : ${Number(setup.entry.reward_to_risk).toFixed(2)}` : "Locked"],
  ] as const;
  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Trade setup
          </h3>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            HTF support → 1H liquidity sweep/reclaim → 15m retest-first entry.
          </p>
        </div>
        <span className="rounded-full border px-3 py-1 text-[10px] font-semibold uppercase tracking-wider" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
          {setup ? label(setup.state) : "Loading"}
        </span>
      </div>

      <div className="mt-4 flex flex-wrap gap-2" aria-label="Planned setup types">
        <span className="rounded-full border px-3 py-1.5 text-xs" style={{ borderColor: "var(--border)", color: "var(--accent-up-text)" }}>Pullback</span>
        <span className="rounded-full border px-3 py-1.5 text-xs" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>15m retest first</span>
        <span className="rounded-full border px-3 py-1.5 text-xs" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>Trigger-high fallback</span>
      </div>

      {registry && (
        <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-3" aria-label="Best setup by timeframe">
          {registry.lanes.map((lane) => {
            const candidate = lane.candidates.find((item) => item.candidate_id === (lane.preferred_candidate_id ?? lane.focus_candidate_id));
            return (
              <div key={lane.timeframe} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>{lane.timeframe} · {label(lane.horizon)}</span>
                  <span className="text-[10px] font-bold uppercase tracking-wider" style={{ color: candidate?.entry_ready ? "var(--accent-up-text)" : "var(--warning-text)" }}>
                    {candidate ? label(candidate.state) : "Unavailable"}
                  </span>
                </div>
                <div className="mt-2 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{candidate ? label(candidate.family) : "No setup"}</div>
                <div className="mt-1 text-[11px] leading-4" style={{ color: "var(--text-secondary)" }}>{candidate?.headline ?? lane.summary}</div>
              </div>
            );
          })}
        </div>
      )}

      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {fields.map(([fieldLabel, value]) => (
          <div key={fieldLabel} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
            <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>{fieldLabel}</div>
            <div className="mt-2 text-sm font-semibold" style={{ color: setup?.entry_ready ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{value}</div>
          </div>
        ))}
      </div>
      <p className="mt-4 border-l-2 pl-3 text-xs leading-5" style={{ borderColor: "var(--warning-text)", color: "var(--text-secondary)" }}>
        {registry?.summary ?? setup?.reason ?? "Setup evidence is loading."} No legacy score is used, and JOVADO never places an order automatically.
      </p>
    </div>
  );
}
