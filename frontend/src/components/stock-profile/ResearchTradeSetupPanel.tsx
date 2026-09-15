const SETUP_TYPES = ["Pullback", "Reversal", "Breakout retest", "Intraday"] as const;

export function ResearchTradeSetupPanel() {
  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Trade setup
          </h3>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            Quantora-style plan structure, held until the JOVADO setup engine validates a real opportunity.
          </p>
        </div>
        <span className="rounded-full border px-3 py-1 text-[10px] font-semibold uppercase tracking-wider" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
          No recommendation yet
        </span>
      </div>

      <div className="mt-4 flex flex-wrap gap-2" aria-label="Planned setup types">
        {SETUP_TYPES.map((type) => (
          <span key={type} className="rounded-full border px-3 py-1.5 text-xs" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
            {type}
          </span>
        ))}
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {["Entry", "Invalidation / SL", "Risk per share", "Target 1", "Target 2", "Target 3"].map((label) => (
          <div key={label} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
            <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>{label}</div>
            <div className="mt-2 text-sm font-semibold" style={{ color: "var(--text-secondary)" }}>Locked</div>
          </div>
        ))}
      </div>
      <p className="mt-4 border-l-2 pl-3 text-xs leading-5" style={{ borderColor: "var(--warning-text)", color: "var(--text-secondary)" }}>
        Values appear only after timeframe, confirmation, entry trigger and invalidation rules are all available. No legacy score is used here.
      </p>
    </div>
  );
}
