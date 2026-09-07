import type { OhlcBar } from "@/types/stock-profile";

// Small SVG-based static renderer — not lightweight-charts, since this
// is a "photo" of 1-N fixed bars (no interactivity, no time axis), and a
// full chart instance per snapshot card would be overkill. Real body/
// wick proportions computed from actual OHLC values, not decorative —
// all bars share one price scale (not independently normalized per bar)
// so relative sizes across a sequence stay accurate too.
export function MiniCandlePhoto({ bars, width = 120, height = 80 }: { bars: OhlcBar[]; width?: number; height?: number }) {
  if (bars.length === 0) return null;

  const lo = Math.min(...bars.map((b) => b.low));
  const hi = Math.max(...bars.map((b) => b.high));
  const range = hi - lo || 1;
  const pad = height * 0.08;
  const plotHeight = height - pad * 2;

  const toY = (price: number) => pad + (1 - (price - lo) / range) * plotHeight;

  const slotWidth = width / bars.length;
  const bodyWidth = Math.max(2, slotWidth * 0.55);

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {bars.map((bar, i) => {
        const cx = slotWidth * i + slotWidth / 2;
        const up = bar.close >= bar.open;
        const color = up ? "var(--accent-up)" : "var(--down)";
        const bodyTop = toY(Math.max(bar.open, bar.close));
        const bodyBottom = toY(Math.min(bar.open, bar.close));
        const bodyHeight = Math.max(1, bodyBottom - bodyTop);
        return (
          <g key={bar.date}>
            <line x1={cx} x2={cx} y1={toY(bar.high)} y2={toY(bar.low)} stroke={color} strokeWidth={1.5} />
            <rect x={cx - bodyWidth / 2} y={bodyTop} width={bodyWidth} height={bodyHeight} fill={color} />
          </g>
        );
      })}
    </svg>
  );
}
