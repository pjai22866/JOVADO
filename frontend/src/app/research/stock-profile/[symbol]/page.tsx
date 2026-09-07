import { Suspense } from "react";
import { notFound } from "next/navigation";
import { ApiError, getStockProfileOverview } from "@/lib/api";
import { isVerdictError } from "@/types/stock-profile";
import { Breadcrumb } from "@/components/stock-profile/Breadcrumb";
import { ActionButtons } from "@/components/stock-profile/ActionButtons";
import { SymbolSearch } from "@/components/stock-profile/SymbolSearch";
import { HeroCard } from "@/components/stock-profile/HeroCard";
import { TechnicalOverviewCard } from "@/components/stock-profile/TechnicalOverviewCard";
import { StockProfileTabs } from "@/components/stock-profile/StockProfileTabs";

export default async function StockProfilePage(props: PageProps<"/research/stock-profile/[symbol]">) {
  const { symbol } = await props.params;
  const upperSymbol = symbol.toUpperCase();

  let overview;
  try {
    overview = await getStockProfileOverview(upperSymbol);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }

  // Smart Engine needs a minimum amount of price history — thinly-traded
  // or newly-listed symbols (e.g. a stock a few days off its IPO) come
  // back as {error: "Insufficient data"} instead of a full Verdict.
  // Price/delivery/seasonality data is still real and shown normally;
  // only the verdict-dependent sections degrade.
  const verdict = isVerdictError(overview.verdict) ? null : overview.verdict;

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
        price={overview.price}
        sector={overview.sector}
        fundamentals={overview.fundamentals}
        verdict={verdict}
      />

      <TechnicalOverviewCard
        trend={overview.trend}
        hourlyTrend={overview.hourly_trend}
        verdict={verdict}
        legacyVerdict={overview.legacy_verdict}
        delivery={overview.delivery}
        seasonality={overview.seasonality}
      />

      <Suspense fallback={null}>
        <StockProfileTabs
          symbol={overview.symbol}
          hasIntraday={overview.has_intraday}
          verdict={verdict}
          price={overview.price}
          intradayActionLevels={overview.intraday_action_levels}
          dailyTrend={overview.trend}
          weeklySmaTrend={overview.weekly_sma_trend}
          hourlyTrend={overview.hourly_trend}
          delivery={overview.delivery}
          seasonality={overview.seasonality}
          oiSummary={overview.oi_summary}
        />
      </Suspense>
    </div>
  );
}
