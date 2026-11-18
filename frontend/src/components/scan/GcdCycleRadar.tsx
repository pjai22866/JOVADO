"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, getGcdCycleRadar, getSymbolResearchReport } from "@/lib/api";
import { PriceChart } from "@/components/stock-profile/PriceChart";
import { formatDisplayDate } from "@/lib/date-format";
import { buildCanonicalChartSeries } from "@/lib/research-v2-adapter";
import type { GcdCycleRadar, GcdDirection, GcdRadarCandidate, GcdRadarStage, GcdTechnicalAlignment } from "@/types/gcd";
import type { SymbolResearchResponse } from "@/types/research-v2";

type RadarFilter = "all" | "ready" | "watch" | "cycle";
type DirectionFilter = "all" | GcdDirection;
type ConfirmationFilter = "all" | "seasonality" | "technical" | "both";
type EvidenceFilter = "all" | "proven" | "validated";
type RegimeFilter = "all" | "supportive" | "not_against";
type ParticipationFilter = "all" | "supporting" | "not_conflicting";
type MonthFilter = "all" | number;
type RadarView = "cards" | "matrix";
type ClusterContext = { sectorStockCount: number; industryStockCount: number };
type SectorCandidateGroup = {
  key: string;
  sector: string;
  candidates: GcdRadarCandidate[];
  stockCount: number;
  clustered: boolean;
};

const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const stageCopy: Record<GcdRadarStage, string> = {
  READY_FOR_REVIEW: "Ready for review",
  WATCH_CLOSELY: "Watch closely",
  CYCLE_ONLY: "Cycle evidence only",
};

function readable(value: string) {
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function stageTone(stage: GcdRadarStage) {
  return stage === "READY_FOR_REVIEW" ? "var(--accent-up-text)" : stage === "WATCH_CLOSELY" ? "var(--warning-text)" : "var(--text-secondary)";
}

const quickQueueStages: Array<{ value: RadarFilter; label: string; description: string; coverageKey: "candidate_count" | "ready_count" | "watching_count" | "cycle_only_count"; tone: string }> = [
  { value: "all", label: "All cycle matches", description: "Full Radar queue", coverageKey: "candidate_count", tone: "var(--text-primary)" },
  { value: "ready", label: "Ready for review", description: "Strongest current checks", coverageKey: "ready_count", tone: "var(--accent-up-text)" },
  { value: "watch", label: "Watch closely", description: "Needs a confirmation check", coverageKey: "watching_count", tone: "var(--warning-text)" },
  { value: "cycle", label: "Cycle evidence only", description: "Historical cycle read", coverageKey: "cycle_only_count", tone: "var(--text-secondary)" },
];

function alignmentTone(value: GcdTechnicalAlignment) {
  return value === "ALIGNED" ? "var(--accent-up-text)" : value === "CONFLICTING" ? "var(--down-text)" : "var(--warning-text)";
}

function hasTechnicalAlignment(candidate: GcdRadarCandidate) {
  return candidate.technical.daily.cycle_alignment === "ALIGNED" && candidate.technical.weekly.cycle_alignment === "ALIGNED";
}

function hasSeasonalityAlignment(candidate: GcdRadarCandidate) {
  return candidate.seasonality.status === "ALIGNED";
}

function hasProvenEvidence(candidate: GcdRadarCandidate) {
  return candidate.cycle.sample_years >= 5 && candidate.cycle.win_rate_pct >= 70;
}

function hasValidatedEvidence(candidate: GcdRadarCandidate) {
  return candidate.validation?.status === "VALIDATED";
}

function hasSupportiveRegime(candidate: GcdRadarCandidate) {
  return candidate.market_regime?.overall === "SUPPORTIVE";
}

function hasSupportiveParticipation(candidate: GcdRadarCandidate) {
  const participation = candidate.participation;
  if (!participation) return false;
  return [
    participation.delivery?.trend === "RISING",
    participation.pre_cycle_delivery?.signal === "BUILDING",
    participation.obv?.trend === "RISING",
    participation.reaction?.label === "ACCUMULATION",
  ].filter(Boolean).length >= 2;
}

function hasParticipationConflict(candidate: GcdRadarCandidate) {
  const participation = candidate.participation;
  if (!participation) return false;
  return participation.delivery?.trend === "FALLING"
    || participation.pre_cycle_delivery?.signal === "FADING"
    || participation.obv?.trend === "FALLING"
    || participation.reaction?.label === "DISTRIBUTION";
}

function isTodayPriority(candidate: GcdRadarCandidate) {
  return candidate.stage === "READY_FOR_REVIEW"
    && hasSeasonalityAlignment(candidate)
    && hasTechnicalAlignment(candidate)
    && hasProvenEvidence(candidate)
    && hasValidatedEvidence(candidate)
    && hasSupportiveRegime(candidate);
}

function closeLabel(value: number | null | undefined) {
  return value == null ? "Unavailable" : `₹${new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)}`;
}

function confirmationText(value: string) {
  return readable(value).replace("For Review", "");
}

function candidateKey(candidate: GcdRadarCandidate) {
  return `${candidate.symbol}-${candidate.cycle.cycle_id}`;
}

function groupCandidatesBySector(candidates: GcdRadarCandidate[]) {
  const sectorBuckets = new Map<string, GcdRadarCandidate[]>();
  const sectorCounts = new Map<string, number>();
  const industryCounts = new Map<string, number>();

  for (const candidate of candidates) {
    const sector = candidate.sector ?? "Sector unavailable";
    const industry = candidate.industry ?? "Industry unavailable";
    if (!sectorBuckets.has(sector)) sectorBuckets.set(sector, []);
    sectorBuckets.get(sector)?.push(candidate);
  }
  for (const [sector, members] of sectorBuckets) {
    sectorCounts.set(sector, new Set(members.map((candidate) => candidate.symbol)).size);
    const industries = new Map<string, Set<string>>();
    for (const member of members) {
      const industry = member.industry ?? "Industry unavailable";
      if (!industries.has(industry)) industries.set(industry, new Set());
      industries.get(industry)?.add(member.symbol);
    }
    for (const [industry, symbols] of industries) industryCounts.set(`${sector}::${industry}`, symbols.size);
  }

  const clustered: SectorCandidateGroup[] = [];
  const independent: GcdRadarCandidate[] = [];
  for (const [sector, members] of sectorBuckets) {
    const stockCount = sectorCounts.get(sector) ?? 0;
    if (sector !== "Sector unavailable" && stockCount > 1) {
      clustered.push({ key: sector, sector, candidates: members, stockCount, clustered: true });
    } else independent.push(...members);
  }
  if (independent.length) {
    clustered.push({ key: "independent", sector: "Other matching stocks", candidates: independent, stockCount: new Set(independent.map((candidate) => candidate.symbol)).size, clustered: false });
  }

  const context = new Map<string, ClusterContext>();
  for (const candidate of candidates) {
    const sector = candidate.sector ?? "Sector unavailable";
    const industry = candidate.industry ?? "Industry unavailable";
    context.set(candidateKey(candidate), {
      sectorStockCount: sectorCounts.get(sector) ?? 1,
      industryStockCount: industryCounts.get(`${sector}::${industry}`) ?? 1,
    });
  }
  return { groups: clustered, context };
}

function ConfirmationMatrix({ candidates, onOpen }: { candidates: GcdRadarCandidate[]; onOpen: (candidate: GcdRadarCandidate) => void }) {
  return <div className="overflow-x-auto rounded-2xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <table className="min-w-[980px] w-full text-left text-xs">
      <caption className="caption-top px-4 py-3 text-left text-sm" style={{ color: "var(--text-secondary)" }}>Every matching cycle remains visible here. “Building” means delivery has risen versus the stock’s own 20-day baseline before or during the relevant cycle window; it is research context, not a trade call.</caption>
      <thead style={{ backgroundColor: "var(--surface-raised)", color: "var(--text-secondary)" }}><tr>{["Stock", "GCD evidence", "Validation", "Regime", "Seasonality", "Daily", "Weekly", "Pre-cycle delivery", "Volume", "OBV", "Review"].map((label) => <th key={label} className="whitespace-nowrap border-b px-3 py-3 font-bold" style={{ borderColor: "var(--border)" }}>{label}</th>)}</tr></thead>
      <tbody>{candidates.map((candidate) => {
        const preCycle = candidate.participation?.pre_cycle_delivery;
        const validation = candidate.validation?.status ?? "UNPROVEN";
        const regime = candidate.market_regime?.overall ?? "NEUTRAL";
        return <tr key={candidateKey(candidate)} className="border-b last:border-0" style={{ borderColor: "var(--border)" }}><td className="px-3 py-3 font-mono font-bold" style={{ color: "var(--text-primary)" }}>{candidate.symbol}<span className="mt-1 block font-sans text-[10px] font-normal" style={{ color: "var(--text-secondary)" }}>{candidate.sector ?? "Sector unavailable"} · {candidate.industry ?? "Industry unavailable"}</span></td><td className="px-3 py-3">{candidate.cycle.sample_years}Y · {candidate.cycle.win_rate_pct.toFixed(0)}%</td><td className="px-3 py-3" style={{ color: validation === "VALIDATED" ? "var(--accent-up-text)" : validation === "WEAK" ? "var(--warning-text)" : "var(--text-secondary)" }}>{confirmationText(validation)}</td><td className="px-3 py-3" style={{ color: regime === "SUPPORTIVE" ? "var(--accent-up-text)" : regime === "AGAINST" ? "var(--down-text)" : "var(--warning-text)" }}>{confirmationText(regime)}</td><td className="px-3 py-3" style={{ color: candidate.seasonality.status === "ALIGNED" ? "var(--accent-up-text)" : "var(--warning-text)" }}>{confirmationText(candidate.seasonality.status)}</td><td className="px-3 py-3" style={{ color: alignmentTone(candidate.technical.daily.cycle_alignment) }}>{confirmationText(candidate.technical.daily.cycle_alignment)}</td><td className="px-3 py-3" style={{ color: alignmentTone(candidate.technical.weekly.cycle_alignment) }}>{confirmationText(candidate.technical.weekly.cycle_alignment)}</td><td className="px-3 py-3" style={{ color: preCycle?.signal === "BUILDING" ? "var(--accent-up-text)" : preCycle?.signal === "FADING" ? "var(--down-text)" : "var(--warning-text)" }}>{preCycle ? `${confirmationText(preCycle.signal)}${preCycle.five_vs_20d !== null ? ` · ${preCycle.five_vs_20d.toFixed(2)}×` : ""}` : "Refresh pending"}</td><td className="px-3 py-3">{candidate.participation?.volume.vs_own_20d?.toFixed(2) ?? "—"}×</td><td className="px-3 py-3">{confirmationText(candidate.participation?.obv.trend ?? "UNAVAILABLE")}</td><td className="px-3 py-3"><button type="button" onClick={() => onOpen(candidate)} className="rounded-lg border px-2.5 py-1.5 font-bold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Open</button></td></tr>;
      })}</tbody>
    </table>
  </div>;
}

function CandidateLiveChart({ symbol }: { symbol: string }) {
  const [report, setReport] = useState<SymbolResearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void getSymbolResearchReport(symbol, { includeCharts: true, signal: controller.signal })
      .then((response) => { if (!controller.signal.aborted) setReport(response); })
      .catch((reason) => { if (!controller.signal.aborted) setError(reason instanceof ApiError ? reason.message : "Live chart is unavailable for this stock."); });
    return () => controller.abort();
  }, [symbol]);
  if (error) return <p className="mt-4 rounded-xl border p-3 text-sm" role="alert" style={{ borderColor: "var(--down)", backgroundColor: "var(--down-tint-bg)", color: "var(--down-text)" }}>{error}</p>;
  if (!report) return <div className="mt-4 h-80 animate-pulse rounded-xl border" aria-label="Loading research chart" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} />;

  // This is deliberately the exact chart used in Research → Stock profile,
  // not a second, simplified Radar chart. `PriceChart` stores drawings under
  // the shared `stock_profile` context, symbol and timeframe, so arrows,
  // levels and notes saved in either place are visible in the other.
  const hasIntraday = report.charts.some((frame) => (frame.timeframe === "1H" || frame.timeframe === "15m") && frame.available);
  return <section className="mt-4 rounded-xl border p-3" aria-label={`${symbol} editable research chart`} style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>
    <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
      <div>
        <p className="text-xs font-bold tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>RESEARCH CHART</p>
        <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>The same saved, editable Research chart. Arrows, levels and notes are shared for this stock and timeframe; use Daily, Weekly, 1H or 15m where available.</p>
      </div>
    </div>
    <PriceChart symbol={symbol} hasIntraday={hasIntraday} initialSeries={buildCanonicalChartSeries(report)} />
  </section>;
}

function CandidateRow({ candidate, dataAsOf, cluster, onOpen }: { candidate: GcdRadarCandidate; dataAsOf?: string; cluster: ClusterContext; onOpen: () => void }) {
  const { cycle, seasonality, technical, participation } = candidate;
  const preCycleDelivery = participation?.pre_cycle_delivery ?? {
    signal: "UNAVAILABLE",
    reason: "Pre-cycle delivery will appear after the next completed Radar refresh.",
    five_vs_20d: null,
    fifteen_vs_20d: null,
    above_baseline_days_15: null,
  };
  const timing = cycle.state === "ACTIVE" ? "Active now" : `Starts in ${cycle.days_to_window}D`;
  const validation = candidate.validation?.status ?? "UNPROVEN";
  const regime = candidate.market_regime?.overall ?? "NEUTRAL";
  const risk = candidate.risk_profile;
  const [chartOpen, setChartOpen] = useState(false);
  return <article className="rounded-2xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><div className="flex flex-wrap items-center gap-2"><h3 className="font-mono text-base font-bold" style={{ color: "var(--text-primary)" }}>{candidate.symbol}</h3><span className="rounded-full px-2 py-0.5 text-xs font-bold" style={{ color: stageTone(candidate.stage), backgroundColor: "var(--surface-raised)" }}>{stageCopy[candidate.stage]}</span>{cluster.sectorStockCount > 1 && <span className="rounded-full border px-2 py-0.5 text-xs font-bold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Sector cluster · {cluster.sectorStockCount} stocks</span>}{cluster.industryStockCount > 1 && <span className="rounded-full border px-2 py-0.5 text-xs font-bold" style={{ borderColor: "var(--warning-text)", color: "var(--warning-text)" }}>Industry cluster · {cluster.industryStockCount} stocks</span>}</div><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{candidate.sector ?? "Sector unavailable"} · {candidate.industry ?? "Industry unavailable"} · {timing}</p></div>
      <div className="flex flex-wrap gap-2"><button type="button" onClick={() => setChartOpen((open) => !open)} aria-expanded={chartOpen} className="rounded-xl border px-3 py-2 text-sm font-bold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>{chartOpen ? "Hide research chart" : "Open research chart"}</button><button type="button" onClick={onOpen} className="rounded-xl border px-3 py-2 text-sm font-bold" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Open GCD detail →</button></div>
    </div>
    <div className="mt-3 grid gap-2 sm:grid-cols-3">
      <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-[10px] font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>VALIDATION</p><p className="mt-1 text-xs font-bold" style={{ color: validation === "VALIDATED" ? "var(--accent-up-text)" : validation === "WEAK" ? "var(--warning-text)" : "var(--text-secondary)" }}>{readable(validation)}{candidate.validation ? ` · ${candidate.validation.test_years}Y held-out` : ""}</p></div>
      <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-[10px] font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>MARKET REGIME</p><p className="mt-1 text-xs font-bold" style={{ color: regime === "SUPPORTIVE" ? "var(--accent-up-text)" : regime === "AGAINST" ? "var(--down-text)" : "var(--warning-text)" }}>{readable(regime)}</p></div>
      <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-[10px] font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>HISTORICAL RANGE</p><p className="mt-1 text-xs font-bold" style={{ color: risk?.status === "CONTAINED" ? "var(--accent-up-text)" : risk?.status === "HIGH_VARIATION" ? "var(--down-text)" : "var(--warning-text)" }}>{risk ? `${readable(risk.status)} · worst −${risk.worst_adverse_pct?.toFixed(2) ?? "—"}%` : "Refresh pending"}</p></div>
    </div>
    <div className="mt-4 grid gap-3 text-sm sm:grid-cols-2 xl:grid-cols-3">
      <div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Cycle window</p><p className="mt-1 font-semibold" style={{ color: "var(--text-primary)" }}>{formatDisplayDate(cycle.anchor_date)} · {cycle.direction === "bullish" ? "Bullish" : "Bearish"}</p></div>
      <div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Last confirmed close</p><p className="mt-1 font-semibold" style={{ color: "var(--text-primary)" }}>{closeLabel(technical.daily.close)}</p><p className="text-xs" style={{ color: "var(--text-secondary)" }}>{dataAsOf ? `As of ${formatDisplayDate(dataAsOf)}` : "As-of date unavailable"}</p></div>
      <div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Historical evidence</p><p className="mt-1 font-semibold" style={{ color: "var(--text-primary)" }}>{cycle.sample_years} years · {cycle.win_rate_pct.toFixed(0)}% win</p><p className="text-xs" style={{ color: cycle.average_return_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{cycle.average_return_pct >= 0 ? "+" : ""}{cycle.average_return_pct.toFixed(2)}% average</p></div>
      <div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Seasonality</p><p className="mt-1 font-semibold" style={{ color: seasonality.status === "ALIGNED" ? "var(--accent-up-text)" : "var(--warning-text)" }}>{readable(seasonality.status)}</p><p className="text-xs leading-4" style={{ color: "var(--text-secondary)" }}>{seasonality.summary}</p></div>
      <div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Technical context</p><p className="mt-1 text-xs">Daily <b style={{ color: alignmentTone(technical.daily.cycle_alignment) }}>{readable(technical.daily.cycle_alignment)}</b> · Weekly <b style={{ color: alignmentTone(technical.weekly.cycle_alignment) }}>{readable(technical.weekly.cycle_alignment)}</b></p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>RSI 14: {technical.daily.rsi14?.toFixed(1) ?? "Unavailable"} / {technical.weekly.rsi14?.toFixed(1) ?? "Unavailable"}</p></div>
      <div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Pre-cycle delivery</p><p className="mt-1 font-semibold" style={{ color: preCycleDelivery.signal === "BUILDING" ? "var(--accent-up-text)" : preCycleDelivery.signal === "FADING" ? "var(--down-text)" : "var(--warning-text)" }}>{readable(preCycleDelivery.signal)}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{preCycleDelivery.five_vs_20d === null ? preCycleDelivery.reason : `5D ${preCycleDelivery.five_vs_20d.toFixed(2)}× · 15D ${preCycleDelivery.fifteen_vs_20d?.toFixed(2) ?? "—"}× own 20D · ${preCycleDelivery.above_baseline_days_15 ?? "—"}/15 above normal`}</p></div>
      <div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Current participation</p><p className="mt-1 text-xs" style={{ color: "var(--text-primary)" }}>OBV <b>{readable(participation.obv.trend)}</b> · Volume {participation.volume.vs_own_20d?.toFixed(2) ?? "—"}×</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Delivery through {participation.delivery.data_as_of ? formatDisplayDate(participation.delivery.data_as_of) : "unavailable"}</p></div>
    </div>
    {chartOpen && <CandidateLiveChart symbol={candidate.symbol} />}
  </article>;
}

export function GcdCycleRadar({ onOpenCandidate }: { onOpenCandidate: (symbol: string, cycleId: string) => void }) {
  const [horizon, setHorizon] = useState(30);
  const [monthFilter, setMonthFilter] = useState<MonthFilter>("all");
  const [stageFilter, setStageFilter] = useState<RadarFilter>("all");
  const [directionFilter, setDirectionFilter] = useState<DirectionFilter>("all");
  const [confirmationFilter, setConfirmationFilter] = useState<ConfirmationFilter>("all");
  const [evidenceFilter, setEvidenceFilter] = useState<EvidenceFilter>("all");
  const [regimeFilter, setRegimeFilter] = useState<RegimeFilter>("all");
  const [participationFilter, setParticipationFilter] = useState<ParticipationFilter>("all");
  const [priorityOnly, setPriorityOnly] = useState(false);
  const [view, setView] = useState<RadarView>("cards");
  const [data, setData] = useState<GcdCycleRadar | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async (nextHorizon: number, nextFilter: RadarFilter, nextMonth: MonthFilter) => {
    setLoading(true); setError(null);
    try {
      // The completed Radar batch is already stored after market. Keep the
      // browser responsive by returning only the requested view, rather than
      // sending the full annual candidate queue for every 7D / 14D click.
      setData(await getGcdCycleRadar(nextMonth === "all" ? nextHorizon : 366, nextFilter, nextMonth === "all" ? undefined : nextMonth));
    }
    catch (reason) {
      const message = reason instanceof ApiError ? reason.message : "Could not load the completed Cycle Radar batch.";
      // A browser can briefly remain connected to the previous local API
      // during a desktop restart. That API treats `radar` as a stock symbol.
      // Keep this as a clear readiness state rather than falsely implying
      // that a stock named RADAR lacks history.
      if (message.includes("GCD needs at least one year of daily candle history for RADAR")) {
        setData({
          status: "WAITING_FOR_REFRESH",
          message: "Cycle Radar is being activated on the local service. Reopen TradON once after the current restart completes.",
          horizon_days: nextHorizon,
          candidates: [],
          coverage: null,
        });
      } else setError(message);
    }
    finally { setLoading(false); }
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => { void load(horizon, stageFilter, monthFilter); }, 0);
    return () => window.clearTimeout(timer);
  }, [horizon, monthFilter, stageFilter, load]);
  const coverage = data?.coverage;
  const buttonStyle = (selected: boolean) => ({ backgroundColor: selected ? "var(--accent-up)" : "var(--surface-raised)", color: selected ? "var(--button-primary-text)" : "var(--text-primary)" });
  const rangeCandidates = data?.candidates ?? [];
  const candidates = rangeCandidates.filter((candidate) => {
    if (directionFilter !== "all" && candidate.cycle.direction !== directionFilter) return false;
    if (confirmationFilter === "seasonality" && !hasSeasonalityAlignment(candidate)) return false;
    if (confirmationFilter === "technical" && !hasTechnicalAlignment(candidate)) return false;
    if (confirmationFilter === "both" && (!hasSeasonalityAlignment(candidate) || !hasTechnicalAlignment(candidate))) return false;
    if (evidenceFilter === "proven" && !hasProvenEvidence(candidate)) return false;
    if (evidenceFilter === "validated" && !hasValidatedEvidence(candidate)) return false;
    if (regimeFilter === "supportive" && !hasSupportiveRegime(candidate)) return false;
    if (regimeFilter === "not_against" && candidate.market_regime?.overall === "AGAINST") return false;
    if (participationFilter === "supporting" && !hasSupportiveParticipation(candidate)) return false;
    if (participationFilter === "not_conflicting" && hasParticipationConflict(candidate)) return false;
    return !priorityOnly || isTodayPriority(candidate);
  });
  const groupedCandidates = groupCandidatesBySector(candidates);
  const priorityCount = rangeCandidates.filter(isTodayPriority).length;
  const selectPriority = () => {
    setStageFilter("ready");
    setDirectionFilter("all");
    setConfirmationFilter("both");
    setEvidenceFilter("proven");
    setRegimeFilter("supportive");
    setParticipationFilter("supporting");
    setPriorityOnly(true);
  };
  const clearFilters = () => {
    setStageFilter("all");
    setDirectionFilter("all");
    setConfirmationFilter("all");
    setEvidenceFilter("all");
    setRegimeFilter("all");
    setParticipationFilter("all");
    setMonthFilter("all");
    setPriorityOnly(false);
  };
  const hasReviewableBatch = data?.status === "READY" || data?.status === "STALE";
  const selectQuickQueueStage = (nextStage: RadarFilter) => {
    setPriorityOnly(false);
    setStageFilter(nextStage);
  };
  const queryLabel = monthFilter === "all"
    ? `Active cycles + cycles beginning within the next ${horizon} calendar days`
    : `${months[monthFilter - 1]} cycle month — full annual calendar`;
  return <section className="mt-5 space-y-5">
    <div className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-bold tracking-[.18em]" style={{ color: "var(--accent-up-text)" }}>AUTOMATIC AFTER-MARKET RESEARCH QUEUE</p><h2 className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-bold" style={{ color: "var(--text-primary)" }}>GCD Cycle Radar</h2><p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Checks every locally stored stock for an active or near-term historical date-window. Each row keeps historical cycle evidence separate from held-out validation, shared Seasonality confirmation, current market regime and participation; this is not an automatic trade call.</p></div><p className="rounded-full px-3 py-2 text-xs font-semibold" style={{ color: data?.status === "STALE" ? "var(--warning-text)" : "var(--text-secondary)", backgroundColor: "var(--surface-raised)" }}>{data?.data_as_of ? `${data.status === "STALE" ? "Verified batch" : "Radar run"} ${formatDisplayDate(data.data_as_of)}` : "Refresh status pending"}</p></div>
    <section aria-live="polite" aria-label="Cycle Radar query status" className="rounded-2xl border p-4" style={{ borderColor: loading ? "var(--accent-up)" : "var(--border)", backgroundColor: loading ? "var(--accent-up-tint-bg)" : "var(--surface)" }}>
      <p className="text-xs font-bold tracking-[.14em]" style={{ color: loading ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{loading ? "RUNNING RADAR VIEW" : "CURRENT RADAR VIEW"}</p>
      <div className="mt-1 flex flex-wrap items-baseline justify-between gap-2"><h3 className="text-base font-bold" style={{ color: "var(--text-primary)" }}>{queryLabel}</h3><span className="rounded-full px-2.5 py-1 text-xs font-bold" style={{ color: loading ? "var(--accent-up-text)" : "var(--text-secondary)", backgroundColor: "var(--surface-raised)" }}>{loading ? "Loading…" : "Loaded"}</span></div>
      <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{loading ? "Reading the saved completed Radar batch for this exact view — this is a filter run, not a fresh market-data download." : `Batch as of ${data?.data_as_of ? formatDisplayDate(data.data_as_of) : "unavailable"} · ${rangeCandidates.length.toLocaleString()} cycle match${rangeCandidates.length === 1 ? "" : "es"} before your extra filters.`}</p>
    </section>
    <section aria-labelledby="quick-queue-heading" className="rounded-2xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-baseline justify-between gap-2"><div><p className="text-xs font-bold tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>QUICK QUEUE</p><h3 id="quick-queue-heading" className="mt-1 text-base font-bold" style={{ color: "var(--text-primary)" }}>What do you want to review?</h3></div><p className="text-xs" style={{ color: "var(--text-secondary)" }}>Choose a stage first; refine it below only if needed.</p></div>
      <div className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-4" role="group" aria-label="Choose a Cycle Radar review stage">
        {quickQueueStages.map((item) => {
          const selected = stageFilter === item.value;
          const count = coverage?.[item.coverageKey] ?? 0;
          return <button key={item.value} type="button" aria-pressed={selected} onClick={() => selectQuickQueueStage(item.value)} className="min-h-24 rounded-xl border px-4 py-3 text-left transition-colors" style={{ borderColor: selected ? "var(--accent-up)" : "var(--border)", backgroundColor: selected ? "var(--accent-up-tint-bg)" : "var(--surface-raised)" }}><span className="block text-sm font-bold" style={{ color: selected ? "var(--accent-up-text)" : "var(--text-primary)" }}>{item.label}</span><span className="mt-1 block text-xs" style={{ color: "var(--text-secondary)" }}>{item.description}</span><span className="mt-2 block font-mono text-xl font-bold" style={{ color: item.tone }}>{count.toLocaleString()}</span></button>;
        })}
      </div>
    </section>
    <div className="space-y-3 rounded-2xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }} aria-label="Cycle Radar filters">
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-1 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>WINDOW</span>
        {[7, 14, 30].map((value) => <button key={value} type="button" aria-pressed={monthFilter === "all" && horizon === value} onClick={() => { setMonthFilter("all"); setHorizon(value); }} className="rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(monthFilter === "all" && horizon === value)}>Next {value}D</button>)}
      </div>
      <div className="flex items-center gap-2">
        <span className="shrink-0 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>CYCLE MONTH</span>
        <div className="flex min-w-0 gap-2 overflow-x-auto pb-1" role="group" aria-label="Filter cycles by calendar month">
          <button type="button" aria-pressed={monthFilter === "all"} onClick={() => setMonthFilter("all")} className="shrink-0 rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(monthFilter === "all")}>All months</button>
          {months.map((month, index) => <button key={month} type="button" aria-pressed={monthFilter === index + 1} onClick={() => setMonthFilter(index + 1)} className="shrink-0 rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(monthFilter === index + 1)}>{month}</button>)}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-1 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>DIRECTION</span>
        {(["all", "bullish", "bearish"] as DirectionFilter[]).map((value) => <button key={value} type="button" aria-pressed={directionFilter === value} onClick={() => { setPriorityOnly(false); setDirectionFilter(value); }} className="rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(directionFilter === value)}>{value === "all" ? "All directions" : value === "bullish" ? "Bullish cycles" : "Bearish cycles"}</button>)}
        <span className="ml-3 mr-1 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>CONFIRMATION</span>
        {(["all", "seasonality", "technical", "both"] as ConfirmationFilter[]).map((value) => <button key={value} type="button" aria-pressed={confirmationFilter === value} onClick={() => { setPriorityOnly(false); setConfirmationFilter(value); }} className="rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(confirmationFilter === value)}>{value === "all" ? "All" : value === "seasonality" ? "Seasonality aligned" : value === "technical" ? "Technical aligned" : "Both aligned"}</button>)}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-1 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>EVIDENCE</span>
        {(["all", "validated", "proven"] as EvidenceFilter[]).map((value) => <button key={value} type="button" aria-pressed={evidenceFilter === value} onClick={() => { setPriorityOnly(false); setEvidenceFilter(value); }} className="rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(evidenceFilter === value)}>{value === "all" ? "All evidence" : value === "validated" ? "Validated held-out years" : "5Y+ · 70%+ win"}</button>)}
        <button type="button" aria-pressed={priorityOnly} onClick={selectPriority} className="ml-1 rounded-full border px-3 py-2 text-sm font-bold" style={{ borderColor: "var(--accent-up)", ...buttonStyle(priorityOnly) }}>Today’s priority {priorityCount > 0 ? `(${priorityCount})` : ""}</button>
        <button type="button" onClick={clearFilters} className="rounded-full px-3 py-2 text-sm font-semibold" style={{ color: "var(--text-secondary)" }}>Clear filters</button>
        <span className="ml-2 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>VIEW</span>
        {(["cards", "matrix"] as RadarView[]).map((value) => <button key={value} type="button" aria-pressed={view === value} onClick={() => setView(value)} className="rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(view === value)}>{value === "cards" ? "Cards" : "Confirmation matrix"}</button>)}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-1 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>REGIME</span>
        {(["all", "supportive", "not_against"] as RegimeFilter[]).map((value) => <button key={value} type="button" aria-pressed={regimeFilter === value} onClick={() => { setPriorityOnly(false); setRegimeFilter(value); }} className="rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(regimeFilter === value)}>{value === "all" ? "All" : value === "supportive" ? "Supportive" : "Not against"}</button>)}
        <span className="ml-3 mr-1 text-xs font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>PARTICIPATION</span>
        {(["all", "supporting", "not_conflicting"] as ParticipationFilter[]).map((value) => <button key={value} type="button" aria-pressed={participationFilter === value} onClick={() => { setPriorityOnly(false); setParticipationFilter(value); }} className="rounded-full px-3 py-2 text-sm font-bold" style={buttonStyle(participationFilter === value)}>{value === "all" ? "All" : value === "supporting" ? "Supporting" : "No conflict"}</button>)}
      </div>
    </div>
    {loading && <div className="h-72 animate-pulse rounded-2xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} />}
    {!loading && error && <div className="rounded-2xl border p-4 text-sm" style={{ borderColor: "var(--down)", color: "var(--down-text)", backgroundColor: "var(--down-tint-bg)" }}><p>{error}</p><button type="button" onClick={() => void load(horizon, stageFilter, monthFilter)} className="mt-3 rounded-lg border px-3 py-2 font-bold" style={{ borderColor: "var(--down)", color: "var(--down-text)" }}>Try again</button></div>}
    {!loading && !error && data?.status === "WAITING_FOR_REFRESH" && <div className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h3 className="font-semibold" style={{ color: "var(--text-primary)" }}>Waiting for the first completed Cycle Radar refresh</h3><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{data.message}</p></div>}
    {!loading && !error && data?.status === "STALE" && <div className="rounded-2xl border p-5" role="status" style={{ borderColor: "var(--warning-text)", backgroundColor: "var(--warning-tint-bg)" }}><h3 className="font-semibold" style={{ color: "var(--warning-text)" }}>Last verified GCD Radar batch is available to review</h3><p className="mt-2 text-sm" style={{ color: "var(--text-primary)" }}>{data.message}</p><div className="mt-3 grid gap-2 text-xs sm:grid-cols-3" style={{ color: "var(--text-secondary)" }}><p>Data as of: {data.data_as_of ? formatDisplayDate(data.data_as_of) : "—"}</p><p>Fresh batch pending for: {data.freshness?.expected_market_date ? formatDisplayDate(data.freshness.expected_market_date) : "—"}</p><p>Automatic retry: after 18:45 IST</p></div><p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>{data.note}</p><button type="button" onClick={() => void load(horizon, stageFilter, monthFilter)} className="mt-4 rounded-lg border px-3 py-2 text-sm font-bold" style={{ borderColor: "var(--warning-text)", color: "var(--warning-text)" }}>Refresh status</button></div>}
    {!loading && !error && hasReviewableBatch && <><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[["Ready for review", coverage?.ready_count ?? 0, "var(--accent-up-text)"], ["Watch closely", coverage?.watching_count ?? 0, "var(--warning-text)"], ["Cycle evidence only", coverage?.cycle_only_count ?? 0, "var(--text-secondary)"], ["Showing after filters", candidates.length, "var(--text-primary)"]].map(([label, value, color]) => <div key={String(label)} className="rounded-2xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-xs" style={{ color: "var(--text-secondary)" }}>{label}</p><p className="mt-1 text-2xl font-bold" style={{ color: String(color) }}>{value}</p></div>)}</div>
      <p className="text-sm" aria-live="polite" style={{ color: "var(--text-secondary)" }}>Showing {candidates.length.toLocaleString()} of {rangeCandidates.length.toLocaleString()} candidates in {monthFilter === "all" ? `the next ${horizon} days` : `${months[monthFilter - 1]} cycle month`}.</p>
      {view === "matrix" && candidates.length > 0 ? <ConfirmationMatrix candidates={candidates} onOpen={(candidate) => onOpenCandidate(candidate.symbol, candidate.cycle.cycle_id)} /> : <div className="space-y-4">{groupedCandidates.groups.map((group) => <section key={group.key} className={group.clustered ? "rounded-2xl border p-3" : "space-y-3"} aria-label={group.clustered ? `${group.sector} sector cluster` : "Other matching stocks"} style={group.clustered ? { borderColor: "var(--accent-up)", backgroundColor: "var(--accent-up-tint-bg)" } : undefined}>{group.clustered && <header className="mb-3 flex flex-wrap items-baseline justify-between gap-2"><div><p className="text-xs font-bold tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>SECTOR CLUSTER</p><h3 className="mt-1 text-base font-bold" style={{ color: "var(--text-primary)" }}>{group.sector}</h3><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>These {group.stockCount} stocks share a sector. Industry badges show the tighter peer cluster.</p></div><span className="rounded-full px-2.5 py-1 text-xs font-bold" style={{ color: "var(--accent-up-text)", backgroundColor: "var(--surface)" }}>{group.candidates.length} cycle match{group.candidates.length === 1 ? "" : "es"}</span></header>}<div className="space-y-3">{group.candidates.map((candidate) => <CandidateRow key={candidateKey(candidate)} candidate={candidate} dataAsOf={data.data_as_of} cluster={groupedCandidates.context.get(candidateKey(candidate)) ?? { sectorStockCount: 1, industryStockCount: 1 }} onOpen={() => onOpenCandidate(candidate.symbol, candidate.cycle.cycle_id)} />)}</div></section>)}{candidates.length === 0 && <div className="rounded-2xl border p-5 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>No cycle matches these filters. Widen one filter to continue your review; this is not a hidden scan failure.</div>}</div>}
      {coverage && <aside className="rounded-2xl border p-4 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h3 className="font-semibold" style={{ color: "var(--text-primary)" }}>Coverage audit</h3><p className="mt-1" style={{ color: "var(--text-secondary)" }}>Checked {coverage.analysed_count.toLocaleString()} of {coverage.universe_count.toLocaleString()} stored symbols. {coverage.insufficient_history_count.toLocaleString()} need longer history · {coverage.stale_data_count.toLocaleString()} have stale candles · {coverage.no_window_count.toLocaleString()} have no qualifying window in the annual Radar range · {coverage.processing_error_count.toLocaleString()} processing issue(s).</p>{coverage.issue && <p className="mt-2" style={{ color: "var(--warning-text)" }}>{coverage.issue}</p>}</aside>}</>}
  </section>;
}
