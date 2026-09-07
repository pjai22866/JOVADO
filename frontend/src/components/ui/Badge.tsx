export type BadgeTone = "up" | "down" | "neutral" | "dim" | "warning";

// "up"/"dim" tint their own background with the same color as their
// text — on a dark background more tint reads as more contrast, but on
// a light background it's the opposite (the bg approaches the text
// color, destroying contrast), so the opacity itself is a per-theme
// token (--badge-tint-pct-*) rather than a hardcoded percentage here.
// "warning" (2026-08-24, Market Structure's "transitional" status)
// follows "down"'s dedicated-tint-bg pattern instead -- both its
// tint-bg and text are independently contrast-checked per theme (see
// globals.css's own comment), not derived from a shared opacity token.
const TONE_STYLES: Record<BadgeTone, { bg: string; text: string }> = {
  up: { bg: "color-mix(in srgb, var(--accent-up) var(--badge-tint-pct-up), transparent)", text: "var(--accent-up-text)" },
  down: { bg: "var(--down-tint-bg)", text: "var(--down-text)" },
  neutral: { bg: "var(--accent-dim)", text: "var(--text-primary)" },
  dim: { bg: "color-mix(in srgb, var(--text-secondary) var(--badge-tint-pct-dim), transparent)", text: "var(--text-secondary)" },
  warning: { bg: "var(--warning-tint-bg)", text: "var(--warning-text)" },
};

export function Badge({ children, tone = "neutral" }: { children: React.ReactNode; tone?: BadgeTone }) {
  const s = TONE_STYLES[tone];
  return (
    <span
      className="inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium tracking-wide"
      style={{ backgroundColor: s.bg, color: s.text }}
    >
      {children}
    </span>
  );
}

const SIGNAL_TONE: Record<string, BadgeTone> = {
  STRONG_BUY: "up",
  BUY: "up",
  HOLD: "neutral",
  SELL: "down",
  STRONG_SELL: "down",
};

export function toneForSignal(signal: string): BadgeTone {
  return SIGNAL_TONE[signal] ?? "neutral";
}

const GRADE_TONE: Record<string, BadgeTone> = {
  STRONG_ACCUMULATION: "up",
  LEADER: "up",
  OUTPERFORMER: "up",
  MODERATE_ACCUMULATION: "neutral",
  INLINE: "neutral",
  WEAK: "dim",
  NO_ACCUMULATION: "down",
  LAGGARD: "down",
  UNKNOWN: "dim",
};

export function toneForGrade(grade: string): BadgeTone {
  return GRADE_TONE[grade] ?? "dim";
}
