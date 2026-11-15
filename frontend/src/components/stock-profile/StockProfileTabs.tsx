"use client";

import { useState, useMemo } from "react";
import { useSearchParams } from "next/navigation";
import { SubTabs, TAB_LABELS, type TabLabel } from "./SubTabs";
import { ChartRow } from "./ChartRow";
import { ResearchSnapshot } from "./ResearchSnapshot";
import { PriceChart } from "./PriceChart";
import { ResearchTechnicalPanel } from "./ResearchTechnicalPanel";
import { ResearchTradeSetupPanel } from "./ResearchTradeSetupPanel";
import { TechnicalTradeToggleCard } from "./TechnicalTradeToggleCard";
import { ResearchCockpitCards, ResearchEvidence, useResearchData } from "./ResearchCockpit";
import { TechnicalOverviewCard } from "./TechnicalOverviewCard";
import { CompanyFinancialsTab } from "./CompanyFinancialsTab";
import { PeersCard } from "./corp-action/PeersCard";
import { AnnouncementsFeed } from "./corp-action/AnnouncementsFeed";
import { IndustryNewsFeed } from "./corp-action/IndustryNewsFeed";
import { GlassCard } from "@/components/ui/GlassCard";
import { GcdCycleExplorer } from "@/components/scan/GcdCycleSection";
import { DeliveryVolumeTab } from "./delivery/DeliveryVolumeTab";
import { MarketParticipationPanel } from "./MarketParticipationPanel";
import { SeasonalityTab } from "./seasonality/SeasonalityTab";
import { FoDataTab } from "./fo/FoDataTab";
import { CorpActionTab } from "./corp-action/CorpActionTab";
import type {
  ChartJumpTarget,
  DailyCandleContextInfo,
  DeliveryInfo,
  OiSummary,
} from "@/types/stock-profile";
import type { CanonicalChartSeries } from "@/lib/research-v2-adapter";
import type { CanonicalResearchReport, ResearchTimeframeChart, SupplementalCompanyFacts } from "@/types/research-v2";
import { getMarketParticipation } from "@/lib/api";

export function StockProfileTabs({
  symbol,
  hasIntraday,
  delivery,
  dailyCandleContext,
  oiSummary,
  initialChartSeries,
  initialReport,
  company,
  expectedDailySession,
  dailyBars,
}: {
  symbol: string;
  hasIntraday: boolean;
  delivery: DeliveryInfo;
  dailyCandleContext: DailyCandleContextInfo | null;
  oiSummary: OiSummary;
  initialChartSeries?: CanonicalChartSeries;
  initialReport?: CanonicalResearchReport;
  company: SupplementalCompanyFacts;
  expectedDailySession: string | null;
  dailyBars: ResearchTimeframeChart["bars"];
}) {
  const searchParams = useSearchParams();
  // Deep-link support for "jump straight to a specific tab" from another
  // page (e.g. the Scan tab's alert rows link to ?tab=Delivery) — a URL
  // param, not lifted state, since this is a navigation between separate
  // routes/pages, not two components already sharing a tree.
  const [activeTab, setActiveTab] = useState<TabLabel>(() => {
    const tabParam = searchParams.get("tab");
    return tabParam && tabParam !== "Technical" && (TAB_LABELS as readonly string[]).includes(tabParam) ? (tabParam as TabLabel) : "Overview";
  });
  const requestedCycle = useMemo(() => ({ symbol }), [symbol]);
  function openTab(tab: TabLabel) {
    setActiveTab(tab);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    window.history.replaceState(window.history.state, "", url);
    window.requestAnimationFrame(() => document.getElementById("research-navigation")?.scrollIntoView({block:"start"}));
  }
  const [jumpTarget, setJumpTarget] = useState<ChartJumpTarget | null>(null);
  const { data: participation, error: participationError } = useResearchData(symbol, getMarketParticipation);
  const participationLoading = participation == null && participationError == null;

  // Jumping to a match only makes sense once the chart (Overview tab) is
  // actually visible — switch tabs in the same handler so the click
  // doesn't silently do nothing while the user is on Delivery.
  function handleJumpToChart(target: ChartJumpTarget) {
    setJumpTarget(target);
    setActiveTab("Overview");
  }

  return (
    <>
      <ResearchSnapshot symbol={symbol} company={company} bars={dailyBars} participation={participation} />
      <div id="research-navigation" className="scroll-mt-24"><SubTabs symbol={symbol} activeTab={activeTab} onTabChange={openTab} /></div>

      {activeTab === "Overview" && (
        <div className="mt-6 space-y-6">
          <ChartRow
            chart={
              <PriceChart
                symbol={symbol}
                hasIntraday={hasIntraday}
                jumpTarget={jumpTarget}
                onExitComparison={() => setJumpTarget(null)}
                initialSeries={initialChartSeries}
                expectedDailySession={expectedDailySession}
                relativeStrength={initialReport?.reports.relative_strength ?? null}
                stretch
              />
            }
            sidebar={<ResearchEvidence symbol={symbol} report={initialReport} participation={participation} loading={participationLoading} error={participationError} onOpen={openTab} />}

          />
          <ResearchCockpitCards symbol={symbol} report={initialReport} participation={participation} delivery={delivery} oiSummary={oiSummary} onOpen={openTab} />
          <details className="rounded-xl border p-4" style={{borderColor:"var(--border)"}}><summary className="min-h-11 py-2 text-sm font-semibold" style={{color:"var(--accent-up-text)"}}>All technical timeframes & trade setup details</summary><div className="mt-4 space-y-4"><TechnicalOverviewCard symbol={symbol} initialReport={initialReport} /><TechnicalTradeToggleCard technical={<ResearchTechnicalPanel symbol={symbol} />} tradeSetup={<ResearchTradeSetupPanel report={initialReport} />} /></div></details>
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
            participation={participation}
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

      {activeTab === "GCD" && <GcdCycleExplorer key={symbol} requested={requestedCycle} fixedSymbol />}
      {activeTab === "Financials" && <div className="mt-6"><CompanyFinancialsTab key={symbol} symbol={symbol} /></div>}
      {activeTab === "Peers" && <div className="mt-6"><GlassCard><h2 className="mb-4 text-lg font-semibold">Industry peer comparison</h2><PeersCard symbol={symbol} /></GlassCard></div>}
      {activeTab === "News" && <div className="mt-6 space-y-5"><GlassCard><h2 className="mb-4 text-lg font-semibold">Company news & official filings</h2><p className="mb-4 text-xs">Source-labelled timeline. Price reactions are observed historical changes, not sentiment or a prediction.</p><AnnouncementsFeed symbol={symbol} /></GlassCard><GlassCard><h2 className="mb-4 text-lg font-semibold">Industry news</h2><IndustryNewsFeed symbol={symbol} /></GlassCard></div>}
      {activeTab === "Corp action" && (
        <div className="mt-6">
          <CorpActionTab symbol={symbol} />
        </div>
      )}
    </>
  );
}
