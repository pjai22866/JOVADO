import { Suspense } from "react";
import { notFound } from "next/navigation";
import { ApiError } from "@/lib/api";
import { getServerSymbolResearchReport as getSymbolResearchReport } from "@/lib/server-api";
import {
  buildCanonicalChartSeries,
  buildResearchPageOverview,
  type CanonicalChartSeries,
  type ResearchPageOverview,
} from "@/lib/research-v2-adapter";
import type { CanonicalResearchReport, SupplementalCompanyFacts, ResearchTimeframeChart } from "@/types/research-v2";
import { Breadcrumb } from "@/components/stock-profile/Breadcrumb";
import { ActionButtons } from "@/components/stock-profile/ActionButtons";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import { StockProfileTabs } from "@/components/stock-profile/StockProfileTabs";

export default async function StockProfilePage(props: PageProps<"/research/stock-profile/[symbol]">) {
  const { symbol } = await props.params;
  const upperSymbol = symbol.toUpperCase();

  let overview: ResearchPageOverview;
  let initialChartSeries: CanonicalChartSeries;
  let initialReport: CanonicalResearchReport;
  let company: SupplementalCompanyFacts;
  let expectedDailySession: string | null;
  let dailyBars: ResearchTimeframeChart["bars"];
  try {
    const canonical = await getSymbolResearchReport(upperSymbol);
    overview = buildResearchPageOverview(canonical);
    initialChartSeries = buildCanonicalChartSeries(canonical);
    initialReport = canonical.report;
    company = canonical.supplemental.company;
    expectedDailySession = canonical.expected_daily_session ?? null;
    dailyBars = canonical.charts.find(frame => frame.timeframe === "D")?.bars ?? [];
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6 px-6 py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Breadcrumb symbol={overview.symbol} />
        <div className="flex flex-wrap items-center gap-3">
          <ActionButtons />
          <SymbolSearch />
        </div>
      </div>

      <Suspense fallback={null}>
        <StockProfileTabs
          key={overview.symbol}
          symbol={overview.symbol}
          hasIntraday={overview.has_intraday}
          delivery={overview.delivery}
          dailyCandleContext={overview.daily_candle_context}
          oiSummary={overview.oi_summary}
          initialChartSeries={initialChartSeries}
          initialReport={initialReport}
          company={company}
          expectedDailySession={expectedDailySession}
          dailyBars={dailyBars}
        />
      </Suspense>
    </div>
  );
}
