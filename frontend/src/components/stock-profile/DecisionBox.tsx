import { computeDecisionBox } from "@/lib/decisionBox";
import type { ActionLevelBand, IntradayActionLevels, Verdict } from "@/types/stock-profile";

function fmtSide(band: ActionLevelBand, which: "sup" | "res"): string {
  const val = band[which];
  if (val !== null) return `₹${val.toFixed(2)}`;
  if (which === "res" && band.res_athigh) return "at highs";
  if (which === "sup" && band.sup_atlow) return "at lows";
  return "N/A";
}

function fmtPct(val: number | null, price: number): string {
  if (val === null || !price) return "";
  const d = ((val - price) / price) * 100;
  return `${d >= 0 ? "+" : ""}${d.toFixed(1)}%`;
}

function LevelChip({ label, value, pct, color }: { label: string; value: string; pct: string; color: string }) {
  return (
    <div className="rounded-lg px-3 py-2" style={{ backgroundColor: "var(--accent-dim)" }}>
      <span className="text-[10px] uppercase" style={{ color: "var(--text-secondary)" }}>
        {label}{" "}
      </span>
      <span className="text-sm font-medium" style={{ color }}>
        {value}
      </span>
      {pct && (
        <span className="ml-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
          {pct}
        </span>
      )}
    </div>
  );
}

function PlanField({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div>
      <div className="text-[9px] uppercase" style={{ color: "var(--text-secondary)" }}>
        {label}
      </div>
      <div className="text-sm font-semibold" style={{ color }}>
        {value}
      </div>
    </div>
  );
}

export function DecisionBox({
  verdict,
  price,
  intradayLevels,
}: {
  verdict: Verdict;
  price: number;
  intradayLevels?: IntradayActionLevels;
}) {
  const box = computeDecisionBox(verdict, price);
  const headlineColor =
    box.direction === "LONG" ? "var(--accent-up-text)" : box.direction === "SHORT" ? "var(--down-text)" : "var(--text-secondary)";

  const al = verdict.action_levels;
  const alPrice = al?.price ?? price;

  return (
    <div>
      <div className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <div className="text-[10px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
          What to do
        </div>
        <div className="mt-1.5 text-base font-semibold" style={{ color: headlineColor }}>
          {box.headline}
        </div>

        {box.entry !== null && (
          <div className="mt-3 grid grid-cols-4 gap-2">
            <PlanField label="Entry" value={`₹${box.entry.toFixed(2)}`} color="var(--text-primary)" />
            <PlanField label="Stop" value={box.stop !== null ? `₹${box.stop.toFixed(2)}` : "—"} color="var(--down-text)" />
            <PlanField label="Target" value={box.target !== null ? `₹${box.target.toFixed(2)}` : "—"} color="var(--accent-up-text)" />
            <PlanField label="R:R" value={box.rr !== null ? `1:${box.rr.toFixed(1)}` : "—"} color="var(--accent-up-text)" />
          </div>
        )}

        {box.against && (
          <div className="mt-3 border-t pt-3" style={{ borderColor: "var(--border)" }}>
            <div className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
              ↺ Against-trend · risky — {box.against.direction} bounce @ {box.against.near} ₹{box.against.entry.toFixed(2)}
            </div>
            <div className="mt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>
              Entry ₹{box.against.entry.toFixed(2)} · Stop ₹{box.against.stop.toFixed(2)} · Target ₹{box.against.target.toFixed(2)} · R:R 1:
              {box.against.rr.toFixed(1)}
            </div>
          </div>
        )}

        {box.why && (
          <div className="mt-3 border-t pt-3 text-[11px]" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
            Why: {box.why}
          </div>
        )}
      </div>

      {al && (
        <div className="mt-4">
          <div className="mb-2 text-[10px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Key levels
          </div>
          <div className="grid grid-cols-[auto_1fr_1fr] items-center gap-x-2 gap-y-2">
            <span className="text-[10px] uppercase" style={{ color: "var(--text-secondary)" }}>
              Daily
            </span>
            <LevelChip label="Sup" value={fmtSide(al.daily, "sup")} pct={fmtPct(al.daily.sup, alPrice)} color="var(--accent-up-text)" />
            <LevelChip label="Res" value={fmtSide(al.daily, "res")} pct={fmtPct(al.daily.res, alPrice)} color="var(--down-text)" />
            <span className="text-[10px] uppercase" style={{ color: "var(--text-secondary)" }}>
              Weekly
            </span>
            <LevelChip label="Sup" value={fmtSide(al.weekly, "sup")} pct={fmtPct(al.weekly.sup, alPrice)} color="var(--accent-up-text)" />
            <LevelChip label="Res" value={fmtSide(al.weekly, "res")} pct={fmtPct(al.weekly.res, alPrice)} color="var(--down-text)" />

            <span className="text-[10px] uppercase" style={{ color: "var(--text-secondary)" }}>
              1H
            </span>
            {intradayLevels?.h1 ? (
              <>
                <LevelChip label="Sup" value={fmtSide(intradayLevels.h1, "sup")} pct={fmtPct(intradayLevels.h1.sup, alPrice)} color="var(--accent-up-text)" />
                <LevelChip label="Res" value={fmtSide(intradayLevels.h1, "res")} pct={fmtPct(intradayLevels.h1.res, alPrice)} color="var(--down-text)" />
              </>
            ) : (
              <span className="col-span-2 text-xs" style={{ color: "var(--text-secondary)" }} title="F&O-eligible symbols only">
                — not available
              </span>
            )}

            <span className="text-[10px] uppercase" style={{ color: "var(--text-secondary)" }}>
              15m
            </span>
            {intradayLevels?.m15 ? (
              <>
                <LevelChip label="Sup" value={fmtSide(intradayLevels.m15, "sup")} pct={fmtPct(intradayLevels.m15.sup, alPrice)} color="var(--accent-up-text)" />
                <LevelChip label="Res" value={fmtSide(intradayLevels.m15, "res")} pct={fmtPct(intradayLevels.m15.res, alPrice)} color="var(--down-text)" />
              </>
            ) : (
              <span className="col-span-2 text-xs" style={{ color: "var(--text-secondary)" }} title="F&O-eligible symbols only">
                — not available
              </span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
