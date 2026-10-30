import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { FoOptionsSnapshot, FoPcrSignal } from "@/types/stock-profile";
import { OiByStrikeChart } from "./OiByStrikeChart";

const PCR_LABEL: Record<FoPcrSignal, string> = {
  OVERSOLD_BULLISH: "Oversold (bullish)",
  OVERBOUGHT_BEARISH: "Overbought (bearish)",
  NEUTRAL: "Neutral",
};

const PCR_TONE: Record<FoPcrSignal, BadgeTone> = {
  OVERSOLD_BULLISH: "up",
  OVERBOUGHT_BEARISH: "down",
  NEUTRAL: "neutral",
};

function Kpi({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "up" | "down" }) {
  return (
    <div className="min-w-0">
      <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {label}
      </div>
      <div
        className="mt-1 text-lg font-semibold"
        style={{ color: tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : "var(--text-primary)" }}
      >
        {value}
      </div>
      {sub && (
        <div className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
          {sub}
        </div>
      )}
    </div>
  );
}

function StrikeTable({ title, rows, color }: { title: string; rows: { strike: number; oi: number }[]; color: string }) {
  return (
    <div className="rounded-xl border p-3" style={{ borderColor: "var(--border)" }}>
      <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color }}>
        {title}
      </div>
      <div className="mt-2">
        {rows.map((r) => (
          <div key={r.strike} className="flex items-center justify-between border-b py-1 text-xs last:border-b-0" style={{ borderColor: "var(--border)" }}>
            <span style={{ color: "var(--text-primary)" }}>₹{r.strike.toFixed(0)}</span>
            <span className="tabular-nums" style={{ color: "var(--text-secondary)" }}>
              {r.oi.toLocaleString("en-IN")}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function OptionsSnapshotCard({ data, showInterpretation = true }: { data: FoOptionsSnapshot; showInterpretation?: boolean }) {
  if (!data.available) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No options data for the latest session.
      </p>
    );
  }

  return (
    <div>
      <p className="mb-3 text-xs" style={{ color: "var(--text-secondary)" }}>Closing session {data.as_of || "unavailable"} · {data.coverage}</p>
      <div className="flex items-baseline justify-between">
        <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
          Nearest expiry: <strong style={{ color: "var(--text-primary)" }}>{data.expiry}</strong>
        </span>
        {data.spot !== null && data.spot !== undefined && (
          <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
            Spot ₹{data.spot.toFixed(2)}
          </span>
        )}
      </div>

      <div className="mt-3 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div>
          <Kpi label="PCR" value={data.pcr !== null && data.pcr !== undefined ? data.pcr.toFixed(3) : "—"} />
          {showInterpretation && data.pcr_signal && (
            <div className="mt-1">
              <Badge tone={PCR_TONE[data.pcr_signal]}>{PCR_LABEL[data.pcr_signal]}</Badge>
            </div>
          )}
        </div>
        <Kpi
          label="Max Pain"
          value={data.max_pain !== null && data.max_pain !== undefined ? `₹${data.max_pain.toFixed(0)}` : "—"}
          sub={data.drift_to_max_pain_pct !== null && data.drift_to_max_pain_pct !== undefined ? `Distance: ${data.drift_to_max_pain_pct >= 0 ? "+" : ""}${data.drift_to_max_pain_pct.toFixed(2)}%` : undefined}
        />
        <Kpi
          label="Largest CE OI"
          value={data.resistance_strike !== null && data.resistance_strike !== undefined ? `₹${data.resistance_strike.toFixed(0)}` : "—"}
          sub="Possible reaction zone"
          tone="down"
        />
        <Kpi
          label="Largest PE OI"
          value={data.support_strike !== null && data.support_strike !== undefined ? `₹${data.support_strike.toFixed(0)}` : "—"}
          sub="Possible reaction zone"
          tone="up"
        />
      </div>

      <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{data.max_pain_scope} {data.max_pain_reason}</p>
      {data.top_ce && data.top_pe && (
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <StrikeTable title="Top 5 CE (Call) by OI" rows={data.top_ce} color="var(--down-text)" />
          <StrikeTable title="Top 5 PE (Put) by OI" rows={data.top_pe} color="var(--accent-up-text)" />
        </div>
      )}

      {data.oi_by_strike && (
        <div className="mt-4">
          <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            OI Distribution Across Strikes
          </div>
          <OiByStrikeChart
            ce={data.oi_by_strike.ce}
            pe={data.oi_by_strike.pe}
            spot={data.spot ?? null}
            maxPain={data.max_pain ?? null}
          />
        </div>
      )}
    </div>
  );
}
