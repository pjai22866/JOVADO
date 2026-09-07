import type { HeatState } from "@/lib/api";
import type { DeliveryState, Divergence, ObvTrend } from "@/types/all-index";

// Tile short-label rule ported from the old dashboard's _render_all_index_tab()
// (tabs/all_index.py:196-198): strip the "Nifty " prefix UNLESS what's left
// starts with a digit (so "Nifty 50" stays "Nifty 50", not the confusing bare
// "50" -- only word-based names like "Nifty Bank" shorten, to "Bank").
export function shortIndexLabel(name: string): string {
  if (!name.startsWith("Nifty ")) return name;
  const rest = name.slice(6);
  return /^\d/.test(rest) ? name : rest;
}

// Short "as of" caption for a stale fallback tile, e.g. "Aug 18" --
// deliberately no year (fallback values won't realistically be a year
// stale) and no time, just enough to signal "this isn't today's number."
export function shortDateLabel(isoDate: string): string {
  const d = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(d.getTime())) return isoDate;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

// Design-review mockup (2026-08-20, "Indices Redesign" artifact, approved):
// tiles moved from a flat solid-fill background to a subtle tint + a 3px
// left accent bar -- calmer at 53-tiles-wide than a solid heatmap fill, and
// echoes the same "colored edge = directional signal" language the
// constituent table's row accent bar already uses, so the tile grid and
// table read as one system instead of two unrelated treatments. Intensity
// still scales with |chg%| (clamped to 3%, matching the old dashboard's own
// clamp), six steps each side -- same band count as before, just a lighter
// touch (6%..21% mix vs. the old 12%..62%, since the accent now also has a
// full-strength left bar carrying the color, not just the fill).
export function tileColors(chgPct: number | null): { bg: string; accent: string } {
  if (chgPct === null) {
    return { bg: "var(--surface)", accent: "var(--border)" };
  }
  const clamped = Math.max(Math.min(chgPct, 3), -3);
  const step = Math.min(Math.floor(Math.abs(clamped) / 0.5), 5); // 0..5
  const intensity = 6 + step * 3; // 6%..21% mix strength
  const token = clamped >= 0 ? "var(--accent-up)" : "var(--down)";
  const bg = `color-mix(in srgb, ${token} ${intensity}%, var(--surface))`;
  return { bg, accent: token };
}

export function dot(state: DeliveryState | "up" | "down" | "na"): string {
  if (state === "high" || state === "up") return "\u{1F7E2}"; // green
  if (state === "mid") return "\u{1F7E1}"; // yellow
  if (state === "low" || state === "down") return "\u{1F534}"; // red
  return "⚪"; // white/neutral
}

export function obvCellLabel(trend: ObvTrend): string {
  if (trend === "Rising") return `${dot("high")} Rising`;
  if (trend === "Falling") return `${dot("low")} Falling`;
  return `${dot("na")} -`;
}

export function divergenceBadge(divergence: Divergence): { icon: string; label: string; color: string } | null {
  if (divergence === "BULLISH") {
    return { icon: "\u{1F3AF}", label: "Bull div", color: "var(--accent-up-text)" };
  }
  if (divergence === "BEARISH") {
    return { icon: "⚠️", label: "Bear div", color: "var(--down-text)" };
  }
  return null;
}

// RSI is a risk-zone color, not an up/down one: red flags overbought
// (>70), teal flags oversold (<30) -- the opposite of what red/teal mean
// everywhere else on this table (up=teal, down=red). Deliberately
// distinct from smaColor below.
export function rsiColor(rsiVal: number | null): string {
  if (rsiVal === null) return "var(--text-secondary)";
  if (rsiVal > 70) return "var(--down-text)";
  if (rsiVal < 30) return "var(--accent-up-text)";
  return "var(--text-primary)";
}

// Same dot() vocabulary as Delivery%, remapped for RSI's inverted
// semantic: oversold (<30) is the "good" green dot here (a buy-zone
// reading, like a "high" delivery% reading is elsewhere), overbought
// (>70) is the red "risk" dot -- mirrors rsiColor's color logic above,
// just as a dot state instead of a direct color.
export function rsiDotState(rsiVal: number | null): DeliveryState {
  if (rsiVal === null) return "-";
  if (rsiVal > 70) return "low";
  if (rsiVal < 30) return "high";
  return "mid";
}

export type RsiBand = "overbought" | "oversold" | "neutral";

export function rsiBand(rsiVal: number | null): RsiBand | null {
  if (rsiVal === null) return null;
  if (rsiVal > 70) return "overbought";
  if (rsiVal < 30) return "oversold";
  return "neutral";
}

// Normal up/down semantic: above the 50-day SMA is bullish (teal), below
// is bearish (red) -- unlike rsiColor above.
export function smaColor(smaPct: number | null): string {
  if (smaPct === null) return "var(--text-secondary)";
  return smaPct >= 0 ? "var(--accent-up-text)" : "var(--down-text)";
}

// Where LTP sits between the 52-week low and high, as a 0-100 marker
// position. Clamped because unadjusted historical rows around a stock
// split can push high_52w/low_52w outside where LTP actually trades
// (confirmed on real data, e.g. KOTAKBANK's raw pre-split high) --
// clamping keeps the marker on the track instead of overflowing it.
export function rangePosition(ltp: number, low52w: number | null, high52w: number | null): number | null {
  if (low52w === null || high52w === null || high52w <= low52w) return null;
  const pct = ((ltp - low52w) / (high52w - low52w)) * 100;
  return Math.max(0, Math.min(100, pct));
}

export function obvAccentColor(trend: ObvTrend): string {
  if (trend === "Rising") return "var(--accent-up)";
  if (trend === "Falling") return "var(--down)";
  return "transparent";
}

// Heat-dot strip colors (approved mockup, 2026-08-20) -- green/amber/red
// from india.symbol_heat (see _classify_heat in all_index.py: OBV Rising
// + RSI oversold score positive -> green, OBV Falling + RSI overbought
// score negative -> red, otherwise amber). No app token exists for
// "amber" specifically (RSI's risk-zone color reuses --down, not a
// third hue), so this introduces the one new literal color the mockup
// called for -- kept here as the single place it's defined, not
// scattered across the tile component.
export function heatDotColor(state: HeatState): string {
  if (state === "green") return "var(--accent-up)";
  if (state === "red") return "var(--down)";
  return "#d4a94e";
}
