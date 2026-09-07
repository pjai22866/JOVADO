import type { MouseEvent } from "react";
import type { HeatState } from "@/lib/api";
import { heatDotColor, shortDateLabel, shortIndexLabel, tileColors } from "./indicesFormat";

interface IndexTileProps {
  name: string;
  value: number | null;
  chgPct: number | null;
  ok: boolean;
  stale?: boolean;
  asOf?: string | null;
  advancingCount: number | null;
  constituentCount: number | null;
  advancingPct: number | null;
  heatDots: HeatState[] | null;
  valueOnlyLabel?: string; // when set, overrides the chg%/shading entirely (F&O Stocks tile)
  active: boolean;
  onClick: () => void;
  onMouseEnter?: (e: MouseEvent) => void;
  onMouseMove?: (e: MouseEvent) => void;
  onMouseLeave?: () => void;
}

const NO_DATA_DOT_COUNT = 15; // placeholder count when there's truly nothing to show at all

// New component rather than reusing SolidTile -- SolidTile hardcodes
// backgroundColor: var(--surface) via inline style, which a passed
// className can't override (inline style wins). Tiles here need a
// per-tile computed color, so they get their own small component
// following SolidTile's shape (rounded-xl border, cursor-pointer, hover).
//
// Design (approved mockup, 2026-08-20 "Indices Tile Redesign"): top row
// is name + "N of M advancing" subtitle (left) and bold %chg (right);
// below that a single-fill breadth bar (width = advancing_pct, not
// split red/green); below that a heat-dot strip, one dot per
// constituent (up to india.symbol_heat's sampling cap of 30 for large
// indices -- see _get_breadth_and_heat in all_index.py). Breadth/heat
// come from a universe-wide daily batch independent of whether the
// index's own live price fetch succeeded, so they render with real
// data even on a stale tile -- only a genuinely no-data tile (ok:false,
// not the F&O pseudo-index) grays everything out, per the approved mock.
export function IndexTile({
  name,
  value,
  chgPct,
  ok,
  stale,
  asOf,
  advancingCount,
  constituentCount,
  advancingPct,
  heatDots,
  valueOnlyLabel,
  active,
  onClick,
  onMouseEnter,
  onMouseMove,
  onMouseLeave,
}: IndexTileProps) {
  const noData = !valueOnlyLabel && !ok;

  // F&O Stocks is a synthetic pseudo-index with no live value (see
  // all_index.py's get_live_index_values -- no ticker, always ok:false)
  // -- gets the app's neutral --accent teal rather than the up/down
  // direction accent, since "182 stocks" isn't a move to color by.
  // A stale fallback and a genuine no-data tile both reuse
  // tileColors(null)'s neutral treatment: coloring an old or absent
  // number as if it were today's move would misrepresent it as current.
  const { bg, accent } = valueOnlyLabel
    ? { bg: "color-mix(in srgb, var(--accent) 10%, var(--surface))", accent: "var(--accent)" }
    : noData || stale
      ? tileColors(null)
      : tileColors(chgPct);
  const up = chgPct !== null && chgPct >= 0;

  let chgLabel: string;
  if (valueOnlyLabel) {
    chgLabel = valueOnlyLabel;
  } else if (noData) {
    chgLabel = "—";
  } else if (stale) {
    chgLabel = value === null ? "—" : value.toLocaleString("en-IN", { maximumFractionDigits: 0 });
  } else {
    chgLabel = chgPct === null ? "—" : `${up ? "+" : ""}${chgPct.toFixed(2)}%`;
  }

  let subtitle: string | null = null;
  if (noData) {
    subtitle = "No data today";
  } else if (stale && asOf) {
    subtitle = `as of ${shortDateLabel(asOf)}`;
  } else if (advancingCount !== null && constituentCount !== null) {
    subtitle = `${advancingCount} of ${constituentCount} advancing`;
  }

  const dots: HeatState[] | null = noData ? null : heatDots;
  const breadthPct = noData ? 100 : (advancingPct ?? null);

  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={onMouseEnter}
      onMouseMove={onMouseMove}
      onMouseLeave={onMouseLeave}
      className={`flex flex-col justify-center gap-1.5 rounded-lg py-2.5 pl-3.5 pr-3 text-left transition-transform hover:-translate-y-px ${noData ? "opacity-60" : ""}`}
      style={{
        backgroundColor: bg,
        borderLeft: `3px solid ${accent}`,
        boxShadow: active ? "0 0 0 1px var(--accent-up)" : "none",
      }}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div
            className="overflow-hidden text-ellipsis whitespace-nowrap text-xs font-semibold leading-tight"
            style={{ color: "var(--text-primary)" }}
          >
            {shortIndexLabel(name)}
          </div>
          {subtitle && (
            <div className="mt-0.5 overflow-hidden text-ellipsis whitespace-nowrap text-[10px] leading-tight" style={{ color: "var(--text-secondary)" }}>
              {subtitle}
            </div>
          )}
        </div>
        <div
          className="whitespace-nowrap text-[15px] font-extrabold leading-tight tabular-nums"
          style={{ color: valueOnlyLabel || noData || stale || chgPct === null ? "var(--text-secondary)" : accent }}
        >
          {chgLabel}
        </div>
      </div>

      {breadthPct !== null && (
        <div className="h-1 overflow-hidden rounded-full" style={{ backgroundColor: "var(--accent-dim)" }}>
          <div
            className="h-full rounded-full"
            style={{ width: `${breadthPct}%`, backgroundColor: noData ? "var(--text-secondary)" : "var(--accent-up)" }}
          />
        </div>
      )}

      {(dots !== null || noData) && (
        <div className="flex h-3.5 items-stretch gap-[2px]">
          {(dots ?? Array<HeatState>(NO_DATA_DOT_COUNT).fill("amber")).map((state, i) => (
            <div
              key={i}
              className="min-w-[2px] flex-1 rounded-sm"
              style={{ backgroundColor: noData ? "var(--text-secondary)" : heatDotColor(state), opacity: noData ? 0.5 : 1 }}
            />
          ))}
        </div>
      )}
    </button>
  );
}
