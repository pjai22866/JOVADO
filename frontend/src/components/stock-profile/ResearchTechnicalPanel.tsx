import Link from "next/link";

const TECHNICAL_AREAS = [
  ["Market structure", "BOS, CHOCH and swing context"],
  ["Momentum", "RSI, velocity and wave quality"],
  ["Trend", "Multi-timeframe trend health"],
  ["Levels", "Support, resistance and liquidity"],
  ["Institutional context", "Delivery, volume and OBV"],
  ["Risk", "Volatility and invalidation context"],
] as const;

export function ResearchTechnicalPanel({ symbol }: { symbol: string }) {
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Technical evidence
          </h3>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            Full clean-room evidence stays in the separate Technical Analyzer, so the Research page remains focused and readable.
          </p>
        </div>
        <Link
          href={`/trend-analyzer?symbol=${encodeURIComponent(symbol)}`}
          className="rounded-full border px-4 py-2 text-xs font-semibold"
          style={{ borderColor: "var(--border)", color: "var(--accent-up-text)" }}
        >
          Open full technical view
        </Link>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {TECHNICAL_AREAS.map(([label, detail]) => (
          <div key={label} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
            <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>{label}</div>
            <div className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{detail}</div>
            <div className="mt-3 text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
              Available in Technical Analyzer
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
