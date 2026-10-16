"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { SubTabs, TAB_LABELS, type TabLabel } from "./SubTabs";
import { ChartRow } from "./ChartRow";
import { PriceChart } from "./PriceChart";
import { ResearchTechnicalPanel } from "./ResearchTechnicalPanel";
import { ResearchTradeSetupPanel } from "./ResearchTradeSetupPanel";
import { TechnicalTradeToggleCard } from "./TechnicalTradeToggleCard";
import { MiniCardRow } from "./MiniCardRow";
import { DeliveryVolumeTab } from "./delivery/DeliveryVolumeTab";
import { MarketParticipationPanel } from "./MarketParticipationPanel";
import { SeasonalityTab } from "./seasonality/SeasonalityTab";
import { FoDataTab } from "./fo/FoDataTab";
import { CorpActionTab } from "./corp-action/CorpActionTab";
import type {
  ChartJumpTarget,
  DailyCandleContextInfo,
  DeliveryInfo,
  MarketParticipation,
  OiSummary,
} from "@/types/stock-profile";
import type { CanonicalChartSeries } from "@/lib/research-v2-adapter";
import type { CanonicalResearchReport } from "@/types/research-v2";
import { ApiError, getMarketParticipation } from "@/lib/api";

export function StockProfileTabs({
  symbol,
  hasIntraday,
  delivery,
  dailyCandleContext,
  oiSummary,
  initialChartSeries,
  initialReport,
}: {
  symbol: string;
  hasIntraday: boolean;
  delivery: DeliveryInfo;
  dailyCandleContext: DailyCandleContextInfo | null;
  oiSummary: OiSummary;
  initialChartSeries?: CanonicalChartSeries;
  initialReport?: CanonicalResearchReport;
}) {
  const searchParams = useSearchParams();
  // Deep-link support for "jump straight to a specific tab" from another
  // page (e.g. the Scan tab's alert rows link to ?tab=Delivery) — a URL
  // param, not lifted state, since this is a navigation between separate
  // routes/pages, not two components already sharing a tree.
  const [activeTab, setActiveTab] = useState<TabLabel>(() => {
    const tabParam = searchParams.get("tab");
    return tabParam && (TAB_LABELS as readonly string[]).includes(tabParam) ? (tabParam as TabLabel) : "Overview";
  });
  const [jumpTarget, setJumpTarget] = useState<ChartJumpTarget | null>(null);
  const [participation, setParticipation] = useState<MarketParticipation | null>(null);
  const [participationError, setParticipationError] = useState<string | null>(null);
  const [participationLoading, setParticipationLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setParticipation(null);
    setParticipationError(null);
    setParticipationLoading(true);
    getMarketParticipation(symbol)
      .then((result) => {
        if (!active) return;
        setParticipation(result);
      })
      .catch((cause) => {
        if (!active) return;
        setParticipationError(cause instanceof ApiError ? cause.message : "Participation data could not be loaded.");
      })
      .finally(() => {
        if (active) setParticipationLoading(false);
      });
    return () => { active = false; };
  }, [symbol]);

  // Jumping to a match only makes sense once the chart (Overview tab) is
  // actually visible — switch tabs in the same handler so the click
  // doesn't silently do nothing while the user is on Delivery.
  function handleJumpToChart(target: ChartJumpTarget) {
    setJumpTarget(target);
    setActiveTab("Overview");
  }

  return (
    <>
      <SubTabs symbol={symbol} activeTab={activeTab} onTabChange={setActiveTab} />

      {activeTab === "Overview" && (
        <div className="mt-6 space-y-6">
          <MarketParticipationPanel
            data={participation}
            loading={participationLoading}
            error={participationError}
            onOpenDetails={() => setActiveTab("Delivery")}
          />
          <ChartRow
            chart={
              <PriceChart
                symbol={symbol}
                hasIntraday={hasIntraday}
                jumpTarget={jumpTarget}
                onExitComparison={() => setJumpTarget(null)}
                initialSeries={initialChartSeries}
              />
            }
            sidebar={
              <TechnicalTradeToggleCard
                technical={<ResearchTechnicalPanel symbol={symbol} />}
                tradeSetup={<ResearchTradeSetupPanel report={initialReport} />}
              />
            }
          />
          <MiniCardRow symbol={symbol} delivery={delivery} oiSummary={oiSummary} />
        </div>
      )}

      {activeTab === "Delivery" && (
        <div className="mt-6 space-y-6">
          <MarketParticipationPanel
            data={participation}
            loading={participationLoading}
            error={participationError}
            detailed
          />
          <DeliveryVolumeTab
            symbol={symbol}
            verdict={delivery.verdict}
            dailyCandleContext={dailyCandleContext}
            onJumpToChart={handleJumpToChart}
          />
        </div>
      )}

      {activeTab === "Seasonality" && (
        <div className="mt-6">
          <SeasonalityTab symbol={symbol} />
        </div>
      )}

      {activeTab === "F&O data" && (
        <div className="mt-6">
          <FoDataTab symbol={symbol} verdict={oiSummary.verdict} />
        </div>
      )}

      {activeTab === "Corp action" && (
        <div className="mt-6">
          <CorpActionTab symbol={symbol} />
        </div>
      )}
    </>
  );
}
