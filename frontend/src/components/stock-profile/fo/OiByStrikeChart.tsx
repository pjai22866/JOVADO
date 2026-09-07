"use client";

import { useState } from "react";
import type { FoOptionStrike } from "@/types/stock-profile";

// Custom SVG, not lightweight-charts: lightweight-charts' x-axis is
// always time-based, with no support for a numeric category axis
// (strike price) or grouped/clustered bars (two bars per category) -
// neither fits what this chart needs. A fixed viewBox scaled via
// width="100%" keeps text/bars proportional at any container width,
// same technique as MiniCardRow's Sparkline.

const W = 760;
const H = 320;
const MARGIN = { top: 16, right: 16, bottom: 34, left: 52 };
const PLOT_W = W - MARGIN.left - MARGIN.right;
const PLOT_H = H - MARGIN.top - MARGIN.bottom;
const MAX_X_LABELS = 12;

function fmtOi(v: number): string {
  if (v >= 1e7) return `${(v / 1e7).toFixed(1)}Cr`;
  if (v >= 1e5) return `${(v / 1e5).toFixed(1)}L`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(0)}K`;
  return String(v);
}

export function OiByStrikeChart({
  ce,
  pe,
  spot,
  maxPain,
}: {
  ce: FoOptionStrike[];
  pe: FoOptionStrike[];
  spot: number | null;
  maxPain: number | null;
}) {
  const [hovered, setHovered] = useState<number | null>(null);

  const strikes = Array.from(new Set([...ce.map((r) => r.strike), ...pe.map((r) => r.strike)])).sort((a, b) => a - b);
  if (strikes.length === 0) return null;

  const ceMap = new Map(ce.map((r) => [r.strike, r.oi]));
  const peMap = new Map(pe.map((r) => [r.strike, r.oi]));
  const maxOi = Math.max(1, ...strikes.map((s) => Math.max(ceMap.get(s) ?? 0, peMap.get(s) ?? 0)));

  const minStrike = strikes[0];
  const maxStrike = strikes[strikes.length - 1];
  const strikeSpan = Math.max(1, maxStrike - minStrike);
  // Half a "typical gap" of padding on each side so the outermost bars
  // aren't clipped against the plot edge.
  const typicalGap = strikeSpan / Math.max(1, strikes.length - 1);
  const xMin = minStrike - typicalGap * 0.6;
  const xMax = maxStrike + typicalGap * 0.6;

  const xScale = (strike: number) => MARGIN.left + ((strike - xMin) / (xMax - xMin)) * PLOT_W;
  const yScale = (oi: number) => MARGIN.top + PLOT_H - (oi / maxOi) * PLOT_H;

  const groupWidth = Math.min(28, (PLOT_W / strikes.length) * 0.7);
  const barWidth = groupWidth / 2 - 1;

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * maxOi);
  const xLabelStep = Math.max(1, Math.ceil(strikes.length / MAX_X_LABELS));

  const active = hovered !== null ? strikes.find((s) => s === hovered) : null;

  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block" }}>
        {/* Y gridlines + labels */}
        {yTicks.map((t) => (
          <g key={t}>
            <line x1={MARGIN.left} x2={W - MARGIN.right} y1={yScale(t)} y2={yScale(t)} style={{ stroke: "var(--border)" }} strokeWidth={1} />
            <text x={MARGIN.left - 6} y={yScale(t)} textAnchor="end" dominantBaseline="middle" style={{ fill: "var(--text-secondary)", fontSize: 9 }}>
              {fmtOi(t)}
            </text>
          </g>
        ))}

        {/* Bars */}
        {strikes.map((s) => {
          const ceOi = ceMap.get(s) ?? 0;
          const peOi = peMap.get(s) ?? 0;
          const cx = xScale(s);
          const isActive = hovered === s;
          return (
            <g
              key={s}
              onMouseEnter={() => setHovered(s)}
              onMouseLeave={() => setHovered((h) => (h === s ? null : h))}
              style={{ cursor: "pointer" }}
            >
              {/* wide invisible hit-area so a thin bar is still easy to hover */}
              <rect x={cx - groupWidth / 2 - 2} y={MARGIN.top} width={groupWidth + 4} height={PLOT_H} fill="transparent" />
              <rect
                x={cx - groupWidth / 2}
                y={yScale(ceOi)}
                width={barWidth}
                height={MARGIN.top + PLOT_H - yScale(ceOi)}
                style={{ fill: "var(--down)", opacity: isActive ? 1 : 0.85 }}
              />
              <rect
                x={cx + 1}
                y={yScale(peOi)}
                width={barWidth}
                height={MARGIN.top + PLOT_H - yScale(peOi)}
                style={{ fill: "var(--accent-up)", opacity: isActive ? 1 : 0.85 }}
              />
            </g>
          );
        })}

        {/* X labels */}
        {strikes.map((s, i) =>
          i % xLabelStep === 0 ? (
            <text key={s} x={xScale(s)} y={H - MARGIN.bottom + 14} textAnchor="middle" style={{ fill: "var(--text-secondary)", fontSize: 9 }}>
              {s.toFixed(0)}
            </text>
          ) : null
        )}

        {/* Spot + Max Pain reference lines */}
        {spot !== null && spot >= xMin && spot <= xMax && (
          <g>
            <line x1={xScale(spot)} x2={xScale(spot)} y1={MARGIN.top} y2={MARGIN.top + PLOT_H} style={{ stroke: "var(--accent-peak)" }} strokeWidth={1.5} strokeDasharray="4 3" />
            <text x={xScale(spot)} y={MARGIN.top - 4} textAnchor="middle" style={{ fill: "var(--accent-peak)", fontSize: 9, fontWeight: 600 }}>
              Spot ₹{spot.toFixed(0)}
            </text>
          </g>
        )}
        {maxPain !== null && maxPain >= xMin && maxPain <= xMax && (
          <g>
            <line x1={xScale(maxPain)} x2={xScale(maxPain)} y1={MARGIN.top} y2={MARGIN.top + PLOT_H} style={{ stroke: "#FACC15" }} strokeWidth={1.5} strokeDasharray="2 3" />
            <text x={xScale(maxPain)} y={MARGIN.top + PLOT_H + 26} textAnchor="middle" style={{ fill: "#FACC15", fontSize: 9, fontWeight: 600 }}>
              Max Pain ₹{maxPain.toFixed(0)}
            </text>
          </g>
        )}
      </svg>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px]" style={{ color: "var(--text-secondary)" }}>
        <span>
          <span style={{ color: "var(--down)" }}>■</span> CE OI &nbsp;
          <span style={{ color: "var(--accent-up)" }}>■</span> PE OI
        </span>
        {active !== null && active !== undefined && (
          <span>
            Strike ₹{active.toFixed(0)}: CE{" "}
            <strong style={{ color: "var(--down-text)" }}>{(ceMap.get(active) ?? 0).toLocaleString("en-IN")}</strong>
            {" · "}PE <strong style={{ color: "var(--accent-up-text)" }}>{(peMap.get(active) ?? 0).toLocaleString("en-IN")}</strong>
          </span>
        )}
      </div>
    </div>
  );
}
