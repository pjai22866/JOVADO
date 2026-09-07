"use client";

import { useState } from "react";
import type { FoStrikeRow } from "@/types/stock-profile";

// Custom SVG, same reasoning as OiByStrikeChart — lightweight-charts
// has no numeric category axis and no grouped-bar support. Diverging
// layout: CE plotted as -ce_chg_oi (so a typical CE OI *increase*
// extends downward, matching the original Streamlit reference's
// convention — a CE decrease can cross back above zero, an accepted
// quirk of that same reference, not something to "fix" here), PE
// plotted as +pe_chg_oi (extends upward). Colors are fixed per series
// (CE=red, PE=teal), not per-value sign — matches "red/teal" as the
// CE-group/PE-group identity, same as the reference chart.

const W = 760;
const H = 320;
const MARGIN = { top: 16, right: 16, bottom: 34, left: 52 };
const PLOT_W = W - MARGIN.left - MARGIN.right;
const PLOT_H = H - MARGIN.top - MARGIN.bottom;
const MAX_X_LABELS = 12;

function fmtChg(v: number): string {
  const sign = v < 0 ? "-" : "";
  const abs = Math.abs(v);
  if (abs >= 1e7) return `${sign}${(abs / 1e7).toFixed(1)}Cr`;
  if (abs >= 1e5) return `${sign}${(abs / 1e5).toFixed(1)}L`;
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(0)}K`;
  return `${sign}${abs}`;
}

export function StrikeOiChangeBarChart({ strikes }: { strikes: FoStrikeRow[] }) {
  const [hovered, setHovered] = useState<number | null>(null);

  if (strikes.length === 0) return null;

  const maxChg = Math.max(1, ...strikes.map((s) => Math.max(Math.abs(s.ce_chg_oi), Math.abs(s.pe_chg_oi))));
  const zeroY = MARGIN.top + PLOT_H / 2;
  const halfH = PLOT_H / 2;

  const minStrike = strikes[0].strike;
  const maxStrike = strikes[strikes.length - 1].strike;
  const strikeSpan = Math.max(1, maxStrike - minStrike);
  const typicalGap = strikeSpan / Math.max(1, strikes.length - 1);
  const xMin = minStrike - typicalGap * 0.6;
  const xMax = maxStrike + typicalGap * 0.6;

  const xScale = (strike: number) => MARGIN.left + ((strike - xMin) / (xMax - xMin)) * PLOT_W;
  // Positive value -> bar extends upward (visually above zero);
  // negative -> downward. Shared by both series; callers pass the
  // already-signed value (CE pre-negated by the caller below).
  const barTopY = (signedValue: number) => (signedValue >= 0 ? zeroY - (signedValue / maxChg) * halfH : zeroY);
  const barHeight = (signedValue: number) => (Math.abs(signedValue) / maxChg) * halfH;

  const barWidth = Math.min(28, (PLOT_W / strikes.length) * 0.7) - 2;
  const yTicks = [-1, -0.5, 0, 0.5, 1].map((f) => f * maxChg);
  const xLabelStep = Math.max(1, Math.ceil(strikes.length / MAX_X_LABELS));

  const active = hovered !== null ? strikes.find((s) => s.strike === hovered) : null;

  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block" }}>
        {yTicks.map((t) => (
          <g key={t}>
            <line
              x1={MARGIN.left}
              x2={W - MARGIN.right}
              y1={zeroY - (t / maxChg) * halfH}
              y2={zeroY - (t / maxChg) * halfH}
              style={{ stroke: t === 0 ? "var(--text-secondary)" : "var(--border)" }}
              strokeWidth={t === 0 ? 1.5 : 1}
            />
            <text
              x={MARGIN.left - 6}
              y={zeroY - (t / maxChg) * halfH}
              textAnchor="end"
              dominantBaseline="middle"
              style={{ fill: "var(--text-secondary)", fontSize: 9 }}
            >
              {fmtChg(t)}
            </text>
          </g>
        ))}

        {strikes.map((s) => {
          const cx = xScale(s.strike);
          const ceSigned = -s.ce_chg_oi;
          const peSigned = s.pe_chg_oi;
          const isActive = hovered === s.strike;
          return (
            <g
              key={s.strike}
              onMouseEnter={() => setHovered(s.strike)}
              onMouseLeave={() => setHovered((h) => (h === s.strike ? null : h))}
              style={{ cursor: "pointer" }}
            >
              <rect x={cx - barWidth / 2 - 2} y={MARGIN.top} width={barWidth + 4} height={PLOT_H} fill="transparent" />
              <rect
                x={cx - barWidth / 2}
                y={barTopY(ceSigned)}
                width={barWidth}
                height={Math.max(0.5, barHeight(ceSigned))}
                style={{ fill: "var(--down)", opacity: isActive ? 1 : 0.85 }}
              />
              <rect
                x={cx - barWidth / 2}
                y={barTopY(peSigned)}
                width={barWidth}
                height={Math.max(0.5, barHeight(peSigned))}
                style={{ fill: "var(--accent-up)", opacity: isActive ? 1 : 0.85 }}
              />
            </g>
          );
        })}

        {strikes.map((s, i) =>
          i % xLabelStep === 0 ? (
            <text key={s.strike} x={xScale(s.strike)} y={H - MARGIN.bottom + 14} textAnchor="middle" style={{ fill: "var(--text-secondary)", fontSize: 9 }}>
              {s.strike.toFixed(0)}
            </text>
          ) : null
        )}
      </svg>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px]" style={{ color: "var(--text-secondary)" }}>
        <span>
          <span style={{ color: "var(--down)" }}>■</span> CE ΔOI (resistance building) &nbsp;
          <span style={{ color: "var(--accent-up)" }}>■</span> PE ΔOI (support building)
        </span>
        {active && (
          <span>
            Strike ₹{active.strike.toFixed(0)}: CE{" "}
            <strong style={{ color: active.ce_chg_oi >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
              {active.ce_chg_oi >= 0 ? "+" : ""}
              {active.ce_chg_oi.toLocaleString("en-IN")}
            </strong>
            {" · "}PE{" "}
            <strong style={{ color: active.pe_chg_oi >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
              {active.pe_chg_oi >= 0 ? "+" : ""}
              {active.pe_chg_oi.toLocaleString("en-IN")}
            </strong>
          </span>
        )}
      </div>
    </div>
  );
}
