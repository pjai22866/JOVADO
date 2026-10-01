import { type CSSProperties, type ReactNode } from "react";

interface GlassCardProps {
  children: ReactNode;
  glow?: "teal" | "red" | "none";
  className?: string;
  style?: CSSProperties;
}

/**
 * JOVADO's standard KPI card treatment — "Signal Bright", confirmed via
 * design review (kpi_card_candidates.html, candidate 2 of 3). This is the
 * one JOVADO-wide reusable card style for KPI-type content: Stock
 * Profile, Scan, Watchlist, and future pages should all use this
 * component rather than inventing their own card treatment.
 *
 * Two parts to the confirmed look:
 *   1. Every card gets a subtle Signal Mint-tinted border (not just the
 *      glowing one) — the brand cue that reads across a whole KPI row.
 *   2. `glow` drives a stronger/wider two-layer box-shadow on top of
 *      that, teal for a bullish/positive emphasis, red for bearish.
 *
 * Contrast this with SolidTile, used for secondary/context blocks — the
 * glass treatment is reserved for the numbers a trader reads first.
 */
function glowShadow(color: string): string {
  return [
    `0 0 46px 6px color-mix(in srgb, ${color} 40%, transparent)`,
    `0 0 110px 26px color-mix(in srgb, ${color} 16%, transparent)`,
  ].join(", ");
}

export function GlassCard({ children, glow = "none", className = "", style }: GlassCardProps) {
  const glowStyle =
    glow === "teal"
      ? { boxShadow: glowShadow("var(--accent-peak)") }
      : glow === "red"
        ? { boxShadow: glowShadow("var(--down)") }
        : undefined;

  return (
    <div
      className={`rounded-2xl border p-5 backdrop-blur-xl backdrop-saturate-150 ${className}`}
      style={{
        borderColor: "color-mix(in srgb, var(--accent-up) 22%, var(--border))",
        backgroundColor: "color-mix(in srgb, var(--surface) 55%, transparent)",
        ...glowStyle,
        ...style,
      }}
    >
      {children}
    </div>
  );
}
