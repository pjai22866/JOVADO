/** score can be negative (STRONG_SELL territory) — bar fills from the
 * center-zero point, not from the left edge, so direction reads at a
 * glance. */
export function ScoreBar({ score, maxScore }: { score: number; maxScore: number }) {
  const clamped = Math.max(-maxScore, Math.min(maxScore, score));
  const pct = (Math.abs(clamped) / maxScore) * 50; // half-width max in each direction
  const positive = clamped >= 0;

  return (
    <div className="relative h-2 w-full overflow-hidden rounded-full" style={{ backgroundColor: "var(--accent-dim)" }}>
      <div className="absolute top-0 bottom-0 left-1/2 w-px" style={{ backgroundColor: "var(--border)" }} />
      <div
        className="absolute top-0 bottom-0 rounded-full"
        style={{
          backgroundColor: positive ? "var(--accent-up)" : "var(--down)",
          width: `${pct}%`,
          left: positive ? "50%" : `${50 - pct}%`,
        }}
      />
    </div>
  );
}
