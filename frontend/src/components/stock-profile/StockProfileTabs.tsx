"use client";

import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { SubTabs, TAB_LABELS, type TabLabel } from "./SubTabs";
import { ChartRow } from "./ChartRow";
import { PriceChart } from "./PriceChart";
import { TechnicalSummaryCard } from "./TechnicalSummaryCard";
import { TradeSetupCard } from "./TradeSetupCard";
import { TechnicalTradeToggleCard } from "./TechnicalTradeToggleCard";
import { MiniCardRow } from "./MiniCardRow";
import { DeliveryVolumeTab } from "./delivery/DeliveryVolumeTab";
import { SeasonalityTab } from "./seasonality/SeasonalityTab";
import { FoDataTab } from "./fo/FoDataTab";
import { CorpActionTab } from "./corp-action/CorpActionTab";
import type {
  ChartJumpTarget,
  DeliveryInfo,
  IntradayActionLevels,
  OiSummary,
  PriceInfo,
  SeasonalityMonth,
  TrendInfo,
  Verdict,
} from "@/types/stock-profile";

export function StockProfileTabs({
  symbol,
  hasIntraday,
  verdict,
  price,
  intradayActionLevels,
  dailyTrend,
  weeklySmaTrend,
  hourlyTrend,
  delivery,
  seasonality,
  oiSummary,
}: {
  symbol: string;
  hasIntraday: boolean;
  verdict: Verdict | null;
  price: PriceInfo;
  intradayActionLevels: IntradayActionLevels;
  dailyTrend: TrendInfo;
  weeklySmaTrend: TrendInfo | null;
  hourlyTrend: TrendInfo | null;
  delivery: DeliveryInfo;
  seasonality: SeasonalityMonth[];
  oiSummary: OiSummary;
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

  // Jumping to a match only makes sense once the chart (Overview tab) is
  // actually visible — switch tabs in the same handler so the click
  // doesn't silently do nothing while the user is on Delivery.
  function handleJumpToChart(target: ChartJumpTarget) {
    setJumpTarget(target);
    setActiveTab("Overview");
  }

  return (
    <>
      <SubTabs activeTab={activeTab} onTabChange={setActiveTab} />

      {activeTab === "Overview" && (
        <div className="mt-6 space-y-6">
          <ChartRow
            chart={
              <PriceChart
                symbol={symbol}
                hasIntraday={hasIntraday}
                jumpTarget={jumpTarget}
                onExitComparison={() => setJumpTarget(null)}
              />
            }
            sidebar={
              <TechnicalTradeToggleCard
                technical={
                  <TechnicalSummaryCard
                    verdict={verdict}
                    price={price.close}
                    dailyTrend={dailyTrend}
                    weeklySmaTrend={weeklySmaTrend}
                    hourlyTrend={hourlyTrend}
                    intradayActionLevels={intradayActionLevels}
                  />
                }
                tradeSetup={<TradeSetupCard verdict={verdict} price={price.close} intradayLevels={intradayActionLevels} />}
              />
            }
          />
          <MiniCardRow delivery={delivery} seasonality={seasonality} oiSummary={oiSummary} />
        </div>
      )}

      {activeTab === "Delivery" && (
        <div className="mt-6">
          <DeliveryVolumeTab symbol={symbol} onJumpToChart={handleJumpToChart} />
        </div>
      )}

      {activeTab === "Seasonality" && (
        <div className="mt-6">
          <SeasonalityTab symbol={symbol} />
        </div>
      )}

      {activeTab === "F&O data" && (
        <div className="mt-6">
          <FoDataTab symbol={symbol} />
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
