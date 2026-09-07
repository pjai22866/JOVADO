"use client";

import { createPortal } from "react-dom";
import { MiniCandlePhoto } from "@/components/stock-profile/delivery/MiniCandlePhoto";
import type { QuickLookHoverState } from "./useQuickLookHover";

const PREVIEW_WIDTH = 140;
const PREVIEW_HEIGHT = 80;
const OFFSET = 16;

// Small floating candlestick preview beside the cursor — reuses
// MiniCandlePhoto (a static SVG renderer, no chart-library instance) since
// this can fire across up to ~750 table rows and a real lightweight-charts
// instance per hover would be far too heavy. Positioned via a fixed-position
// portal rather than inline, so it never affects row/tile layout or gets
// clipped by a scrolling ancestor's overflow.
export function HoverPreview({ hover }: { hover: QuickLookHoverState }) {
  const { x, y, name, bars, loading, available } = hover;

  const left = typeof window !== "undefined" ? Math.min(x + OFFSET, window.innerWidth - PREVIEW_WIDTH - 12) : x + OFFSET;
  const top = typeof window !== "undefined" ? Math.min(y + OFFSET, window.innerHeight - PREVIEW_HEIGHT - 48) : y + OFFSET;

  const hasBars = available && bars && bars.length > 0;

  return createPortal(
    <div className="pointer-events-none fixed z-[90]" style={{ left, top }}>
      <div
        className="rounded-lg border p-2 shadow-lg"
        style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
      >
        <div className="mb-1 text-[10px] font-medium" style={{ color: "var(--text-secondary)" }}>
          {name} · 1D
        </div>
        <div className="flex items-center justify-center" style={{ width: PREVIEW_WIDTH - 16, height: PREVIEW_HEIGHT }}>
          {loading && (
            <div className="h-full w-full animate-pulse rounded" style={{ backgroundColor: "var(--accent-dim)" }} />
          )}
          {!loading && hasBars && <MiniCandlePhoto bars={bars!} width={PREVIEW_WIDTH - 16} height={PREVIEW_HEIGHT} />}
          {!loading && !hasBars && (
            <span className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
              No chart data
            </span>
          )}
        </div>
        <div className="mt-1 text-[9px]" style={{ color: "var(--text-secondary)" }}>
          Click for full
        </div>
      </div>
    </div>,
    document.body
  );
}
