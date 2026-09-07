"use client";

import { useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { QuickLookChart } from "./QuickLookChart";
import { IndexConstituentsTable } from "./IndexConstituentsTable";

interface ChartTarget {
  kind: "index" | "stock";
  name: string;
  statLabel: string;
  statValue: string;
}

// Renders inline directly under the clicked tile's own category row (see
// IndexTileGrid.tsx) -- the top chart and the constituent table for one
// index, plus the click-to-swap wiring between them. `chartTarget` is
// owned here (not inside IndexConstituentsTable) since the table can't see
// its sibling chart -- clicking a row just changes this state, which
// QuickLookChart picks up as a prop change (no key involved), so the same
// chart instance is reused for the swap instead of being recreated.
export function IndexDrilldownPanel({
  indexName,
  advancingCount,
  constituentCount,
}: {
  indexName: string;
  advancingCount: number | null;
  constituentCount: number | null;
}) {
  const indexTarget: ChartTarget = {
    kind: "index",
    name: indexName,
    statLabel: "Advancing",
    statValue: advancingCount !== null && constituentCount !== null ? `${advancingCount} of ${constituentCount}` : "—",
  };
  const [chartTarget, setChartTarget] = useState<ChartTarget>(indexTarget);

  const isStock = chartTarget.kind === "stock";

  return (
    <div className="mt-3 space-y-4">
      <GlassCard>
        {isStock && (
          <button
            onClick={() => setChartTarget(indexTarget)}
            className="mb-2 text-xs"
            style={{ color: "var(--accent-up-text)" }}
          >
            ← Index chart
          </button>
        )}
        <QuickLookChart kind={chartTarget.kind} name={chartTarget.name} statLabel={chartTarget.statLabel} statValue={chartTarget.statValue} />
      </GlassCard>

      <IndexConstituentsTable
        indexName={indexName}
        selectedSymbol={isStock ? chartTarget.name : null}
        onRowClick={(symbol, rsi) =>
          setChartTarget({ kind: "stock", name: symbol, statLabel: "RSI", statValue: rsi === null ? "—" : rsi.toFixed(0) })
        }
      />
    </div>
  );
}
