import { Suspense } from "react";
import { notFound } from "next/navigation";
import { ApiError, getStockProfileOverview, getSymbolResearchReport } from "@/lib/api";
import {
  buildCanonicalChartSeries,
  buildResearchPageOverview,
  type CanonicalChartSeries,
  type ResearchPageOverview,
} from "@/lib/research-v2-adapter";
import type { CanonicalResearchReport } from "@/types/research-v2";
import { Breadcrumb } from "@/components/stock-profile/Breadcrumb";
import { ActionButtons } from "@/components/stock-profile/ActionButtons";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import { HeroCard } from "@/components/stock-profile/HeroCard";
import { TechnicalOverviewCard } from "@/components/stock-profile/TechnicalOverviewCard";
import { StockProfileTabs } from "@/components/stock-profile/StockProfileTabs";

export default async function StockProfilePage(props: PageProps<"/research/stock-profile/[symbol]">) {
  const { symbol } = await props.params;
  const upperSymbol = symbol.toUpperCase();

  let overview: ResearchPageOverview;
  let initialChartSeries: CanonicalChartSeries | undefined;
  let initialReport: CanonicalResearchReport | undefined;
  try {
    overview = await getStockProfileOverview(upperSymbol);
  } catch {
    try {
      const canonical = await getSymbolResearchReport(upperSymbol);
      overview = buildResearchPageOverview(canonical);
      initialChartSeries = buildCanonicalChartSeries(canonical);
      initialReport = canonical.report;
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) notFound();
      throw e;
    }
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

      <HeroCard
        symbol={overview.symbol}
        name={overview.name}
        price={overview.price}
        sector={overview.sector}
        fundamentals={overview.fundamentals}
      />

      <TechnicalOverviewCard symbol={overview.symbol} initialReport={initialReport} />

      <Suspense fallback={null}>
        <StockProfileTabs
          symbol={overview.symbol}
          hasIntraday={overview.has_intraday}
          delivery={overview.delivery}
          seasonality={overview.seasonality}
          oiSummary={overview.oi_summary}
          initialChartSeries={initialChartSeries}
        />
      </Suspense>
    </div>
  );
}
