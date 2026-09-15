import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type {
  CanonicalLevelZone,
  CanonicalResearchReport,
  DataStatus,
  NumericValue,
  ResearchTimeframe,
  SymbolResearchResponse,
} from "@/types/research-v2";
import type { QuicklookChartResponse, QuicklookTimeframe } from "@/types/all-index";

const TIMEFRAMES: ResearchTimeframe[] = ["M", "W", "D", "1H", "15m"];
const TIMEFRAME_LABEL: Record<ResearchTimeframe, string> = {
  M: "1M",
  W: "1W",
  D: "1D",
  "1H": "1H",
  "15m": "15m",
};

function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function numberValue(value: NumericValue | null | undefined): number | null {
  if (value === null || value === undefined) return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function formatNumber(value: NumericValue | null | undefined, digits = 2): string {
  const parsed = numberValue(value);
  return parsed === null ? "—" : parsed.toLocaleString("en-IN", { maximumFractionDigits: digits });
}

function toneForDirection(value: string | null | undefined): BadgeTone {
  if (!value) return "dim";
  if (/(BULL|UP|POSITIVE|HEALTHY|READY)/.test(value)) return "up";
  if (/(BEAR|DOWN|NEGATIVE|EXHAUSTED|REVERSAL_RISK)/.test(value)) return "down";
  if (/(WEAKENING|TRANSITION|PULLBACK|EXTENDED|MIXED|DEVELOPING)/.test(value)) return "warning";
  return "neutral";
}

function statusTone(status: DataStatus | string): BadgeTone {
  if (status === "READY" || status === "COMPLETE") return "up";
  if (status === "PARTIAL" || status === "STALE") return "warning";
  return "dim";
}

function formatConfirmed(value: string | null): string {
  if (!value) return "Not available";
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }).format(new Date(value));
}

function Metric({ label, value, tone }: { label: string; value: string; tone?: BadgeTone }) {
  const color = tone === "up"
    ? "var(--accent-up-text)"
    : tone === "down"
      ? "var(--down-text)"
      : tone === "warning"
        ? "var(--warning-text)"
        : "var(--text-primary)";
  return (
    <div className="min-w-0">
      <p className="text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>
        {label}
      </p>
      <p className="mt-0.5 truncate text-xs font-medium" style={{ color }} title={value}>
        {value}
      </p>
    </div>
  );
}

function LevelLine({ label, zone }: { label: string; zone: CanonicalLevelZone | null }) {
  if (!zone) {
    return <Metric label={label} value="Not established" />;
  }
  return (
    <div>
      <p className="text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>
        {label}
      </p>
      <p className="mt-0.5 text-xs font-semibold tabular-nums" style={{ color: zone.current_role === "SUPPORT" ? "var(--accent-up-text)" : "var(--down-text)" }}>
        ₹{formatNumber(zone.lower)}–₹{formatNumber(zone.upper)}
      </p>
      <p className="mt-0.5 text-[10px]" style={{ color: "var(--text-secondary)" }}>
        {TIMEFRAME_LABEL[zone.timeframe]} · {humanize(zone.hierarchy)} · {humanize(zone.lifecycle)}
      </p>
    </div>
  );
}

export function CanonicalTopDownBanner({ report }: { report: CanonicalResearchReport }) {
  const trend = report.reports.trend.multi_timeframe;
  const levels = report.reports.support_resistance;
  return (
    <GlassCard>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={toneForDirection(trend.bias)}>{humanize(trend.bias)}</Badge>
          <Badge tone={statusTone(report.core_status)}>{humanize(report.core_status)}</Badge>
          <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
            Confirmed-candle analysis · {humanize(report.market_session_state)} session
          </span>
        </div>
        <span className="text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>
          Data through {report.exchange_session_date}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-6">
        <Metric label="HTF bias" value={humanize(trend.bias)} tone={toneForDirection(trend.bias)} />
        <Metric label="Context" value={humanize(trend.context)} tone={toneForDirection(trend.context)} />
        <Metric label="Analysis scope" value={humanize(trend.bias_scope)} />
        <Metric label="Anchor / confirm" value={`${trend.anchor_timeframe ?? "—"} / ${trend.confirmation_timeframe ?? "—"}`} />
        <Metric label="Confirmed spot" value={levels.spot === null ? "—" : `₹${formatNumber(levels.spot)}`} />
        <Metric label="Trade setup" value="Locked — rules pending" tone="warning" />
      </div>

      <p className="mt-4 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
        {trend.summary}
      </p>
    </GlassCard>
  );
}

export function CanonicalLevelSummary({ report }: { report: CanonicalResearchReport }) {
  const selected = report.reports.support_resistance.selected;
  return (
    <GlassCard>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-[family-name:var(--font-heading)] text-base font-semibold" style={{ color: "var(--text-primary)" }}>
            Decision levels
          </h2>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            Canonical zones selected from the same multi-timeframe snapshot.
          </p>
        </div>
        <Badge tone={selected.currently_testing.length ? "warning" : "neutral"}>
          {selected.currently_testing.length ? `${selected.currently_testing.length} zone testing` : "Between zones"}
        </Badge>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-4 lg:grid-cols-6">
        <LevelLine label="Nearest support" zone={selected.nearest_support} />
        <LevelLine label="Nearest resistance" zone={selected.nearest_resistance} />
        <LevelLine label="Strongest support" zone={selected.strongest_support} />
        <LevelLine label="Strongest resistance" zone={selected.strongest_resistance} />
        <LevelLine label="Major support" zone={selected.major_support} />
        <LevelLine label="Major resistance" zone={selected.major_resistance} />
      </div>
    </GlassCard>
  );
}

export function CanonicalTechnicalGrid({ report }: { report: CanonicalResearchReport }) {
  const trendByTf = new Map(report.reports.trend.timeframes.map((item) => [item.timeframe, item]));
  const rsiByTf = new Map(report.reports.rsi_momentum.timeframes.map((item) => [item.timeframe, item]));
  const velocityByTf = new Map(report.reports.velocity.timeframes.map((item) => [item.timeframe, item]));
  const structureByTf = new Map(report.reports.market_structure.timeframes.map((item) => [item.timeframe, item]));
  const riskByTf = new Map(report.reports.volatility_risk.timeframes.map((item) => [item.timeframe, item]));
  const levelByTf = new Map(report.reports.support_resistance.timeframes.map((item) => [item.timeframe, item]));
  const coverageByTf = new Map(report.timeframe_coverage.map((item) => [item.timeframe, item]));

  return (
    <section aria-labelledby="timeframe-analysis-title">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 id="timeframe-analysis-title" className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Multi-timeframe technical reading
          </h2>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            M → W → D → 1H → 15m. Developing candles are shown as context and never overwrite confirmed analysis.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {TIMEFRAMES.map((timeframe) => {
          const trend = trendByTf.get(timeframe);
          const rsi = rsiByTf.get(timeframe);
          const velocity = velocityByTf.get(timeframe);
          const structure = structureByTf.get(timeframe);
          const risk = riskByTf.get(timeframe);
          const levels = levelByTf.get(timeframe);
          const coverage = coverageByTf.get(timeframe);
          const support = levels?.zones
            .filter((zone) => zone.current_role === "SUPPORT" && !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle))
            .sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))[0] ?? null;
          const resistance = levels?.zones
            .filter((zone) => zone.current_role === "RESISTANCE" && !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle))
            .sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))[0] ?? null;
          const unavailableReason = trend?.reason ?? rsi?.reason ?? velocity?.reason ?? structure?.reason ?? levels?.reason;

          return (
            <GlassCard key={timeframe} className="p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-[family-name:var(--font-heading)] text-base font-semibold" style={{ color: "var(--text-primary)" }}>
                  {TIMEFRAME_LABEL[timeframe]}
                </h3>
                <Badge tone={statusTone(coverage?.status ?? "UNAVAILABLE")}>{humanize(coverage?.status ?? "UNAVAILABLE")}</Badge>
              </div>

              {trend?.status === "READY" ? (
                <div className="mt-3 space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <Metric label="Trend" value={humanize(trend.state)} tone={toneForDirection(trend.state)} />
                    <Metric label="Health" value={humanize(trend.health?.state)} tone={toneForDirection(trend.health?.state)} />
                    <Metric label="Phase" value={humanize(trend.phase)} tone={toneForDirection(trend.phase)} />
                    <Metric label="Strength" value={humanize(trend.strength)} tone={toneForDirection(trend.strength)} />
                    <Metric label="RSI 14" value={formatNumber(rsi?.rsi14, 1)} tone={numberValue(rsi?.rsi14) !== null && numberValue(rsi?.rsi14)! >= 60 ? "up" : numberValue(rsi?.rsi14) !== null && numberValue(rsi?.rsi14)! <= 40 ? "down" : "neutral"} />
                    <Metric label="RSI wave" value={humanize(rsi?.wave?.character)} />
                    <Metric label="Velocity" value={`${humanize(velocity?.direction)} · ${humanize(velocity?.pace)}`} tone={toneForDirection(velocity?.direction)} />
                    <Metric label="Path" value={humanize(velocity?.path_quality)} />
                    <Metric label="External" value={humanize(structure?.external?.state)} tone={toneForDirection(structure?.external?.state)} />
                    <Metric label="Internal" value={humanize(structure?.internal?.state)} tone={toneForDirection(structure?.internal?.state)} />
                    <Metric label="ATR %" value={formatNumber(risk?.atr_percent, 2)} />
                    <Metric label="Range" value={humanize(risk?.range_state)} />
                  </div>
                  <div className="border-t pt-3" style={{ borderColor: "var(--border)" }}>
                    <div className="grid grid-cols-2 gap-3">
                      <LevelLine label="Buying zone" zone={support} />
                      <LevelLine label="Resistance" zone={resistance} />
                    </div>
                  </div>
                </div>
              ) : (
                <p className="mt-4 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
                  {unavailableReason ?? "This timeframe does not yet have enough confirmed history."}
                </p>
              )}

              <div className="mt-4 border-t pt-3" style={{ borderColor: "var(--border)" }}>
                <p className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
                  {coverage?.confirmed_candles ?? 0} confirmed candles
                </p>
                <p className="mt-1 text-[10px]" style={{ color: "var(--text-secondary)" }}>
                  Through {formatConfirmed(coverage?.confirmed_through ?? null)}
                </p>
                {coverage?.has_developing_candle && (
                  <p className="mt-2 text-[10px]" style={{ color: "var(--warning-text)" }}>
                    Live pulse forming{coverage.developing_completion_ratio !== null ? ` · ${Math.round(Number(coverage.developing_completion_ratio) * 100)}%` : ""}
                  </p>
                )}
              </div>
            </GlassCard>
          );
        })}
      </div>
    </section>
  );
}

export function CanonicalCoveragePanel({ report }: { report: CanonicalResearchReport }) {
  return (
    <details className="rounded-2xl border px-5 py-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <summary className="cursor-pointer text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
        Engine and data coverage
      </summary>
      <p className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>
        Optional provider data is clearly marked instead of being estimated or invented.
      </p>
      <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {report.sections.map((section) => (
          <div key={section.name} className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)" }}>
            <div className="min-w-0">
              <p className="truncate text-xs font-medium" style={{ color: "var(--text-primary)" }}>{humanize(section.name)}</p>
              <p className="truncate text-[10px]" style={{ color: "var(--text-secondary)" }}>{section.reason ?? section.engine_version}</p>
            </div>
            <Badge tone={statusTone(section.coverage)}>{humanize(section.coverage)}</Badge>
          </div>
        ))}
      </div>
      <div className="mt-4 rounded-lg border px-3 py-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
        <p className="text-xs font-semibold" style={{ color: "var(--warning-text)" }}>Trade setup remains locked</p>
        <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{report.trade_setup.reason}</p>
      </div>
    </details>
  );
}

export function canonicalChartLevels(report: CanonicalResearchReport) {
  const keyMap: Record<ResearchTimeframe, "1m" | "1w" | "1d" | "1h" | "15m"> = {
    M: "1m",
    W: "1w",
    D: "1d",
    "1H": "1h",
    "15m": "15m",
  };
  const result: Partial<Record<"1m" | "1w" | "1d" | "1h" | "15m", { support: { price: number; confluent: boolean }[]; resistance: { price: number; confluent: boolean }[] }>> = {};
  const quality = (zone: CanonicalLevelZone) => {
    const hierarchy = zone.hierarchy === "HTF_MAJOR" ? 300 : zone.hierarchy === "TIMEFRAME_MAJOR" ? 200 : 100;
    return hierarchy + (zone.strong_reactions * 20) + (zone.independent_reactions * 5) + (zone.confluence_timeframes.length * 15);
  };
  const selectForChart = (zones: CanonicalLevelZone[], role: "SUPPORT" | "RESISTANCE") => {
    const candidates = zones.filter((zone) => zone.current_role === role);
    if (!candidates.length) return [];
    const nearest = [...candidates].sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))[0];
    const strongest = [...candidates].sort((a, b) => quality(b) - quality(a))[0];
    const major = [...candidates]
      .filter((zone) => zone.hierarchy !== "TACTICAL")
      .sort((a, b) => quality(b) - quality(a))[0];
    return [...new Map([nearest, strongest, major].filter(Boolean).map((zone) => [zone.zone_id, zone])).values()];
  };
  for (const frame of report.reports.support_resistance.timeframes) {
    const active = frame.zones.filter((zone) => !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle));
    result[keyMap[frame.timeframe]] = {
      support: selectForChart(active, "SUPPORT").map((zone) => ({ price: Number(zone.center), confluent: zone.confluence_timeframes.length > 1 })),
      resistance: selectForChart(active, "RESISTANCE").map((zone) => ({ price: Number(zone.center), confluent: zone.confluence_timeframes.length > 1 })),
    };
  }
  return result;
}

export function canonicalChartData(response: SymbolResearchResponse): Partial<Record<QuicklookTimeframe, QuicklookChartResponse>> {
  const keyMap: Record<ResearchTimeframe, QuicklookTimeframe> = {
    M: "1m",
    W: "1w",
    D: "1d",
    "1H": "1h",
    "15m": "15m",
  };
  const result: Partial<Record<QuicklookTimeframe, QuicklookChartResponse>> = {};
  for (const frame of response.charts) {
    result[keyMap[frame.timeframe]] = {
      available: frame.available,
      reason: frame.available ? undefined : "not_available",
      source: "upstox_live",
      bars: frame.bars.map((bar) => ({
        date: bar.date,
        open: Number(bar.open),
        high: Number(bar.high),
        low: Number(bar.low),
        close: Number(bar.close),
        volume: bar.volume,
      })),
    };
  }
  return result;
}
