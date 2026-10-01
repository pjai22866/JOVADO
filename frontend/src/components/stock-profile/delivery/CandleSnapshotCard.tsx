import { SolidTile } from "@/components/ui/SolidTile";
import { MiniCandlePhoto } from "./MiniCandlePhoto";
import { OutcomeLine } from "./OutcomeLine";
import { formatSnapshotDate } from "./formatSnapshotDate";
import type { ChartJumpTarget, SingleDaySnapshot } from "@/types/stock-profile";

// Distance -> a bounded, intuitive percentage: 0 distance = 100%,
// decaying smoothly, never negative. Purely presentational — the raw
// z-scored Euclidean distance itself has no natural upper bound to
// normalize against.
function similarityPct(distance: number): number {
  return Math.round((100 / (1 + distance)) * 10) / 10;
}

export function CandleSnapshotCard({
  snapshot,
  onJumpToChart,
}: {
  snapshot: SingleDaySnapshot;
  onJumpToChart?: (target: ChartJumpTarget) => void;
}) {
  return (
    <SolidTile
      onClick={
        onJumpToChart
          ? () =>
              onJumpToChart({
                target: { from: snapshot.target.date, to: snapshot.target.date },
                match: { from: snapshot.match.date, to: snapshot.match.date },
              })
          : undefined
      }
    >
      <div className="text-center text-xs font-medium" style={{ color: "var(--accent-up-text)" }}>
        {similarityPct(snapshot.distance)}% similar
      </div>

      <div className="mt-3 grid grid-cols-2 gap-4">
        <div className="text-center">
          <MiniCandlePhoto bars={[snapshot.target]} width={100} height={90} />
          <div className="mt-1 text-[10px] font-medium" style={{ color: "var(--accent-up-text)" }}>
            {formatSnapshotDate(snapshot.target.date)}
          </div>
          {snapshot.target.delivery_pct !== null && (
            <div className="text-[10px]" style={{ color: "var(--text-primary)" }}>
              {snapshot.target.delivery_pct}% delivery
              {snapshot.target.shock_ratio !== null ? ` · ${snapshot.target.shock_ratio}x` : ""}
            </div>
          )}
          {(snapshot.target.delivery_percentile !== null || snapshot.target.volume_ratio !== null) && (
            <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
              {snapshot.target.delivery_percentile !== null ? `P${snapshot.target.delivery_percentile.toFixed(0)} delivery` : ""}
              {snapshot.target.delivery_percentile !== null && snapshot.target.volume_ratio !== null ? " · " : ""}
              {snapshot.target.volume_ratio !== null ? `${snapshot.target.volume_ratio.toFixed(2)}x volume` : ""}
            </div>
          )}
        </div>
        <div className="text-center">
          <MiniCandlePhoto bars={[snapshot.match]} width={100} height={90} />
          <div className="mt-1 text-[10px] font-medium" style={{ color: "var(--accent-up-text)" }}>
            {formatSnapshotDate(snapshot.match.date)}
          </div>
        </div>
      </div>

      <div className="mt-3 border-t pt-2" style={{ borderColor: "var(--border)" }}>
        <OutcomeLine outcome={snapshot.outcome} />
      </div>
    </SolidTile>
  );
}
