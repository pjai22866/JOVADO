import type { BadgeTone } from "@/components/ui/Badge";
import type { SeasonalVerdict } from "@/types/stock-profile";

// Mapped onto the existing 4-tone vocabulary (up/down/neutral/dim) rather
// than inventing a new "warning" color — JOVADO's token set doesn't have
// one, and these 4 already span the range this banner needs.
const LABEL_TONE: Record<string, BadgeTone> = {
  Aligned: "up",
  "Weak season": "dim",
  Conflicting: "neutral",
  "Avoid-leaning": "down",
  Avoid: "down",
  Neutral: "neutral",
};

const TONE_COLOR: Record<BadgeTone, string> = {
  up: "var(--accent-up)",
  down: "var(--down)",
  neutral: "var(--text-secondary)",
  dim: "var(--text-secondary)",
  // Not reachable via LABEL_TONE above (this banner's own verdicts never
  // map to "warning") -- present only because BadgeTone gained this
  // variant for Market Structure's "transitional" status (2026-08-24)
  // and Record<BadgeTone, string> must stay exhaustive.
  warning: "var(--warning-text)",
};

export function SeasonalVerdictBanner({ verdict }: { verdict: SeasonalVerdict }) {
  const tone = LABEL_TONE[verdict.label] ?? "neutral";
  const color = TONE_COLOR[tone];

  return (
    <div
      className="rounded-2xl border p-4"
      style={{ backgroundColor: `color-mix(in srgb, ${color} 12%, transparent)`, borderColor: `color-mix(in srgb, ${color} 30%, transparent)` }}
    >
      <div className="text-sm font-semibold" style={{ color }}>
        {verdict.label}
      </div>
      <div className="mt-1 text-sm" style={{ color: "var(--text-primary)" }}>
        {verdict.detail}
      </div>
      <div className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>
        Seasonal: <span style={{ color: "var(--text-primary)", fontWeight: 500 }}>{verdict.seasonal_bias}</span>
        {" · "}
        Weekly trend: <span style={{ color: "var(--text-primary)", fontWeight: 500 }}>{verdict.weekly_trend}</span>
        {verdict.window_3m_avg_return !== null && (
          <>
            {" · "}
            {verdict.window_3m_months} window:{" "}
            <span style={{ color: "var(--text-primary)", fontWeight: 500 }}>
              {verdict.window_3m_avg_return >= 0 ? "+" : ""}
              {verdict.window_3m_avg_return.toFixed(1)}%
            </span>
          </>
        )}
      </div>
    </div>
  );
}
