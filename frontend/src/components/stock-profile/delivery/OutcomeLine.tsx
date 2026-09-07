import type { SnapshotOutcome } from "@/types/stock-profile";

function fmtPct(v: number | null): string {
  if (v === null) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;
}

function pctColor(v: number | null): string {
  if (v === null) return "var(--text-secondary)";
  return v >= 0 ? "var(--accent-up-text)" : "var(--down-text)";
}

// Plain-language outcome line, per the confirmed snapshot card design:
// forward returns at 5d/10d/20d, breakout confirmation, max drawdown.
export function OutcomeLine({ outcome }: { outcome: SnapshotOutcome }) {
  return (
    <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[11px]">
      <span>
        5d <span style={{ color: pctColor(outcome.return_5d), fontWeight: 500 }}>{fmtPct(outcome.return_5d)}</span>
      </span>
      <span>
        10d <span style={{ color: pctColor(outcome.return_10d), fontWeight: 500 }}>{fmtPct(outcome.return_10d)}</span>
      </span>
      <span>
        20d <span style={{ color: pctColor(outcome.return_20d), fontWeight: 500 }}>{fmtPct(outcome.return_20d)}</span>
      </span>
      <span style={{ color: outcome.breakout_10d ? "var(--accent-up-text)" : "var(--text-secondary)" }}>
        {outcome.breakout_10d ? "Breakout confirmed" : "No breakout"}
      </span>
      <span style={{ color: "var(--text-secondary)" }}>Max drawdown {fmtPct(outcome.max_drawdown_10d)}</span>
    </div>
  );
}
