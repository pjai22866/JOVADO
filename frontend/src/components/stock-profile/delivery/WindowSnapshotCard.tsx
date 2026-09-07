import { SolidTile } from "@/components/ui/SolidTile";
import { MiniCandlePhoto } from "./MiniCandlePhoto";
import { OutcomeLine } from "./OutcomeLine";
import { formatSnapshotDate } from "./formatSnapshotDate";
import type { ChartJumpTarget, MultiDayWindowSnapshot } from "@/types/stock-profile";

function similarityPct(distance: number): number {
  return Math.round((100 / (1 + distance)) * 10) / 10;
}

// Width scales with the window's own real length (capped) — a 4-day and
// a 15-day window are NOT forced to the same visual width, per the
// confirmed design ("each showing its own real length").
function widthForBars(count: number): number {
  return Math.min(Math.max(count * 14, 60), 300);
}

export function WindowSnapshotCard({
  snapshot,
  onJumpToChart,
}: {
  snapshot: MultiDayWindowSnapshot;
  onJumpToChart?: (target: ChartJumpTarget) => void;
}) {
  return (
    <SolidTile
      onClick={
        onJumpToChart
          ? () =>
              onJumpToChart({
                target: {
                  from: snapshot.target.bars[0].date,
                  to: snapshot.target.bars[snapshot.target.bars.length - 1].date,
                },
                match: { from: snapshot.match.bars[0].date, to: snapshot.match.end_date },
              })
          : undefined
      }
    >
      <div className="text-center text-xs font-medium" style={{ color: "var(--accent-up-text)" }}>
        {similarityPct(snapshot.distance)}% similar
      </div>

      <div className="mt-3 space-y-3">
        <div className="text-center">
          <MiniCandlePhoto bars={snapshot.target.bars} width={widthForBars(snapshot.target.bars.length)} height={80} />
          <div className="mt-1 text-[10px] font-medium" style={{ color: "var(--accent-up-text)" }}>
            {formatSnapshotDate(snapshot.target.bars[0]?.date)} → {formatSnapshotDate(snapshot.target.bars[snapshot.target.bars.length - 1]?.date)} (
            {snapshot.target.bars.length}d)
          </div>
          {snapshot.target.avg_deliv_pct !== null && (
            <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
              avg deliv {snapshot.target.avg_deliv_pct}%
            </div>
          )}
        </div>
        <div className="text-center">
          <MiniCandlePhoto bars={snapshot.match.bars} width={widthForBars(snapshot.match.bars.length)} height={80} />
          <div className="mt-1 text-[10px] font-medium" style={{ color: "var(--accent-up-text)" }}>
            {formatSnapshotDate(snapshot.match.bars[0]?.date)} → {formatSnapshotDate(snapshot.match.end_date)} ({snapshot.match.bars.length}d)
          </div>
        </div>
      </div>

      <div className="mt-3 border-t pt-2" style={{ borderColor: "var(--border)" }}>
        <OutcomeLine outcome={snapshot.outcome} />
      </div>
    </SolidTile>
  );
}
