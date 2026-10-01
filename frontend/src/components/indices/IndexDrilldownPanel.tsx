"use client";

import { useEffect, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getIndexConstituents, getIndexTrendAnalysis } from "@/lib/api";
import type { IndexConstituentRow } from "@/types/all-index";
import type { TrendAnalysisResponse } from "@/types/trend-analyzer";
import { QuickLookChart } from "./QuickLookChart";
import { IndexConstituentsTable } from "./IndexConstituentsTable";
import { SectorTechnicalSnapshot } from "./SectorTechnicalSnapshot";
import { OfficialDealWatch } from "./OfficialDealWatch";
import { IndexStockOutperformance } from "./IndexStockOutperformance";
import { OfficialMembershipAudit } from "./OfficialMembershipAudit";
import { IndexGfsCandidates } from "./IndexGfsCandidates";
import { TrendPullbackPlan } from "./TrendPullbackPlan";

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
  isSector = false,
}: {
  indexName: string;
  advancingCount: number | null;
  constituentCount: number | null;
  isSector?: boolean;
}) {
  const indexTarget: ChartTarget = {
    kind: "index",
    name: indexName,
    statLabel: "Advancing",
    statValue: advancingCount !== null && constituentCount !== null ? `${advancingCount} of ${constituentCount}` : "—",
  };
  const [chartTarget, setChartTarget] = useState<ChartTarget>(indexTarget);
  const [sectorAnalysis, setSectorAnalysis] = useState<TrendAnalysisResponse | null>(null);
  const [sectorStocks, setSectorStocks] = useState<IndexConstituentRow[] | null>(null);
  const [sectorError, setSectorError] = useState<string | null>(null);
  const [membershipVersion, setMembershipVersion] = useState(0);

  useEffect(() => {
    if (!isSector) return;
    let active = true;
    getIndexTrendAnalysis(indexName)
      .then((response) => {
        if (active) setSectorAnalysis(response);
      })
      .catch((cause) => {
        if (active) setSectorError(cause instanceof ApiError ? cause.message : "Couldn't load sector technical structure.");
      });
    getIndexConstituents(indexName)
      .then((response) => {
        if (active) setSectorStocks(response.stocks);
      })
      .catch((cause) => {
        if (active) setSectorError(cause instanceof ApiError ? cause.message : "Couldn't load sector constituents.");
      });
    return () => {
      active = false;
    };
  }, [indexName, isSector, membershipVersion]);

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

      <IndexGfsCandidates
        key={indexName}
        indexName={indexName}
        onSelectSymbol={(symbol) => setChartTarget({ kind: "stock", name: symbol, statLabel: "GFS RSI band", statValue: "Selected" })}
      />

      {isStock && <TrendPullbackPlan key={`${indexName}-${chartTarget.name}`} indexName={indexName} symbol={chartTarget.name} />}

      {isSector && sectorError && (
        <GlassCard>
          <p className="text-sm" style={{ color: "var(--down-text)" }}>{sectorError}</p>
        </GlassCard>
      )}

      {isSector && !sectorError && (
        <SectorTechnicalSnapshot
          indexName={indexName}
          analysis={sectorAnalysis}
          stocks={sectorStocks ?? []}
          onSelectSymbol={(stock) =>
            setChartTarget({ kind: "stock", name: stock.symbol, statLabel: "RSI", statValue: stock.rsi === null ? "—" : stock.rsi.toFixed(0) })
          }
        />
      )}

      {isSector && <OfficialMembershipAudit indexName={indexName} onSynced={() => setMembershipVersion((version) => version + 1)} />}

      {isSector && <IndexStockOutperformance
        indexName={indexName}
        onSelectSymbol={(symbol) => setChartTarget({ kind: "stock", name: symbol, statLabel: "Relative performance", statValue: "Selected" })}
      />}

      {isSector && <OfficialDealWatch indexName={indexName} />}

      {(!isSector || sectorStocks !== null) && (
        <IndexConstituentsTable
          indexName={indexName}
          prefetchedData={isSector && sectorStocks !== null ? {
            index_name: indexName,
            category: "Sector",
            ticker: null,
            constituent_count: constituentCount ?? sectorStocks.length,
            stocks: sectorStocks,
          } : undefined}
          selectedSymbol={isStock ? chartTarget.name : null}
          onRowClick={(symbol, rsi) =>
            setChartTarget({ kind: "stock", name: symbol, statLabel: "RSI", statValue: rsi === null ? "—" : rsi.toFixed(0) })
          }
        />
      )}
    </div>
  );
}
