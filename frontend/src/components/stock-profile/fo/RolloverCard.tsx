import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { FoRollover, FoRolloverSignal } from "@/types/stock-profile";

const SIGNAL_LABEL: Record<FoRolloverSignal, string> = {
  STRONG: "Strong (bulls confident)",
  NORMAL: "Normal",
  WEAK: "Weak",
  VERY_WEAK: "Very Weak (exit signal)",
};

const SIGNAL_TONE: Record<FoRolloverSignal, BadgeTone> = {
  STRONG: "up",
  NORMAL: "neutral",
  WEAK: "dim",
  VERY_WEAK: "down",
};

export function RolloverCard({ data, showSignal = true }: { data: FoRollover; showSignal?: boolean }) {
  if (!data.available || data.rollover_pct === undefined || !data.signal) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Needs 2+ active expiries to compute rollover.
      </p>
    );
  }

  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
      <div>
        <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
          {showSignal ? "Rollover %" : "Next-series OI share"}
        </div>
        <div className="mt-1 text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          {data.rollover_pct.toFixed(1)}%
        </div>
        <div className="mt-1">
          {showSignal
            ? <Badge tone={SIGNAL_TONE[data.signal]}>{SIGNAL_LABEL[data.signal]}</Badge>
            : <Badge tone="dim">Descriptive only</Badge>}
        </div>
      </div>
      <div>
        <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
          Current OI
        </div>
        <div className="mt-1 text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          {data.current_oi?.toLocaleString("en-IN")}
        </div>
        <div className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
          Exp: {data.current_expiry}
        </div>
      </div>
      <div>
        <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
          Next OI
        </div>
        <div className="mt-1 text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          {data.next_oi?.toLocaleString("en-IN")}
        </div>
        <div className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
          Exp: {data.next_expiry}
        </div>
      </div>
    </div>
  );
}
