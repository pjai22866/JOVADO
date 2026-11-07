import { finiteLevel, timeframeLevels, timeframeReadiness, levelReviewNotes } from "@/lib/timeframe-level-reading";
import { Badge } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type { CanonicalLevelZone, CanonicalResearchReport, NumericValue, ResearchTimeframe } from "@/types/research-v2";

const TIMEFRAMES: ResearchTimeframe[] = ["M", "W", "D", "1H", "15m"];

const META: Record<ResearchTimeframe, { label: string; role: string; color: string }> = {
  M: { label: "1M", role: "Market context", color: "var(--chart-level-monthly)" },
  W: { label: "1W", role: "Direction", color: "var(--chart-level-weekly)" },
  D: { label: "1D", role: "Swing setup", color: "var(--chart-level-daily)" },
  "1H": { label: "1H", role: "Confirmation", color: "var(--chart-level-hourly)" },
  "15m": { label: "15m", role: "Entry timing", color: "var(--chart-level-intraday)" },
};

function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

const number = finiteLevel;

function price(value: NumericValue | null | undefined): string {
  const parsed = number(value);
  return parsed === null ? "—" : `₹${parsed.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function range(zone: CanonicalLevelZone | null): string {
  return zone ? `${price(zone.lower)}–${price(zone.upper)}` : "Not established";
}

function compactDate(value: string | null | undefined): string {
  if (!value) return "No confirmed close";
  return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" }).format(new Date(value));
}

function proximity(zone: CanonicalLevelZone | null): string {
  if (!zone) return "Not established";
  const state = zone.live_probe?.state;
  if (state === "INSIDE_ZONE") return "Testing now";
  if (state === "WICK_PROBE") return "Wick probe";
  if (state === "APPROACHING") return "Near now";
  if (state === "PENDING_CLOSE_BREAK") return "Close pending";
  const distance = number(zone.distance_from_spot_pct);
  return distance === null ? "Reference level" : `${distance.toFixed(distance < 1 ? 2 : 1)}% away`;
}

function TradeLevel({
  label,
  value,
  helper,
  accent,
}: {
  label: string;
  value: string;
  helper: string;
  accent: "up" | "down" | "neutral";
}) {
  const color = accent === "up" ? "var(--accent-up-text)" : accent === "down" ? "var(--down-text)" : "var(--text-primary)";
  return (
    <div className="rounded-lg border px-2.5 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
      <p className="text-[9px] font-semibold uppercase tracking-[0.1em]" style={{ color }}>{label}</p>
      <p className="mt-1 min-w-0 text-xs font-semibold leading-5 tabular-nums" style={{ color: "var(--text-primary)", overflowWrap: "anywhere" }}>{value}</p>
      <p className="mt-0.5 text-[10px] leading-4" style={{ color: "var(--text-secondary)" }}>{helper}</p>
    </div>
  );
}

/** One readable, non-scored dossier per canonical timeframe. */
export function TimeframeIntelligenceCards({ report, onViewChart }: { report: CanonicalResearchReport; onViewChart?: (timeframe: ResearchTimeframe) => void }) {
  return (
    <section aria-labelledby="timeframe-intelligence-title">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em]" style={{ color: "var(--accent-up-text)" }}>Top-down technical map</p>
          <h2 id="timeframe-intelligence-title" className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Five timeframe cards
          </h2>
          <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            Monthly context → Weekly direction → Daily setup → 1H confirmation → 15m timing. Chart and cards use the same selected zones. Each condition requires that timeframe’s candle close; a wick is not confirmation.
          </p>
        </div>
        <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>Data through {report.exchange_session_date}</span>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {TIMEFRAMES.map((timeframe) => {
          const meta = META[timeframe];
          const trend = report.reports.trend.timeframes.find((item) => item.timeframe === timeframe);
          const structure = report.reports.market_structure.timeframes.find((item) => item.timeframe === timeframe);
          const context = report.reports.multi_timeframe_context.timeframes.find((item) => item.timeframe === timeframe);
          const formation = report.reports.candle_formations.timeframes.find((item) => item.timeframe === timeframe);
          const chartPatterns = report.reports.chart_patterns?.timeframes.find((item) => item.timeframe === timeframe);
          const chartPattern = chartPatterns?.primary_pattern ?? null;
          const livePattern = chartPatterns?.developing_preview ?? null;
          const momentum = report.reports.rsi_momentum.timeframes.find((item) => item.timeframe === timeframe);
          const velocity = report.reports.velocity.timeframes.find((item) => item.timeframe === timeframe);
          const volatility = report.reports.volatility_risk.timeframes.find((item) => item.timeframe === timeframe);
          const liquidityFrame = report.reports.liquidity.timeframes.find((item) => item.timeframe === timeframe);
          const liquidity = liquidityFrame?.pools.filter((item) => item.event).sort((left, right) => (right.event?.swept_at ?? "").localeCompare(left.event?.swept_at ?? ""))[0] ?? null;
          const levels = timeframeLevels(report, timeframe);
          const candle = formation?.primary_pattern
            ? humanize(formation.primary_pattern.pattern)
            : formation?.latest_anatomy
              ? `${humanize(formation.latest_anatomy.direction)} ${humanize(formation.latest_anatomy.body_class)} candle`
              : formation?.reason ?? "No confirmed pattern";
          const compression = formation?.primary_pattern?.family === "COMPRESSION"
            ? humanize(formation.primary_pattern.pattern)
            : volatility?.range_state
              ? humanize(volatility.range_state)
              : "No confirmed compression";
          const action = timeframeReadiness(report, timeframe);
          const spot = price(report.reports.support_resistance.spot);
          const bullishAbove = price(levels.bullishAbove);
          const bearishBelow = price(levels.bearishBelow);

          return (
            <GlassCard key={timeframe} className="flex min-h-[430px] flex-col p-4" style={{ borderTop: `3px solid ${meta.color}` }}>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>{meta.label}</p>
                  <p className="mt-0.5 text-[10px] font-semibold uppercase tracking-[0.12em]" style={{ color: meta.color }}>{meta.role}</p>
                </div>
                <Badge tone={action.tone}>{action.label}</Badge>
              </div>

              <p className="mt-2 text-[10px] tabular-nums" style={{ color: "var(--text-secondary)" }}>Shared confirmed spot {spot} · {report.reports.support_resistance.spot_timeframe ?? "—"}<br />{meta.label} confirmed through {compactDate(levels.frame?.confirmed_through ?? context?.confirmed_through ?? trend?.confirmed_through)} IST</p>

              <div className="mt-3 rounded-lg border p-2.5" style={{ borderColor: "var(--border)", backgroundColor: "color-mix(in srgb, var(--surface) 70%, var(--bg))" }}>
                <p className="text-[9px] font-semibold uppercase tracking-[0.12em]" style={{ color: action.tone === "warning" ? "var(--warning-text)" : "var(--text-secondary)" }}>What to do now</p>
                <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-primary)" }}>{action.detail}</p>
              </div>

              <div className="mt-3 grid grid-cols-2 gap-2">
                <TradeLevel label="Support / buy-watch zone" value={range(levels.nearest_support)} helper={proximity(levels.nearest_support)} accent="up" />
                <TradeLevel label="Resistance / sell-watch zone" value={range(levels.nearest_resistance)} helper={proximity(levels.nearest_resistance)} accent="down" />
                <TradeLevel label="Bullish close above" value={bullishAbove} helper="Breakout acceptance" accent="up" />
                <TradeLevel label="Bearish close below" value={bearishBelow} helper="Support invalidation" accent="down" />
              </div>

              <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
                {levels.overlap ? "The close thresholds below describe each zone separately; they do not resolve this overlap or confirm an entry. " : levels.bullishAbove != null ? `After a ${meta.label} close above ${bullishAbove}, review bullish acceptance or a retest. ` : "Bullish acceptance level is not established. "}
                {!levels.overlap && (levels.bearishBelow != null ? `A ${meta.label} close below ${bearishBelow} invalidates this support reference; review downside structure.` : "Support invalidation level is not established.")}
              </p>
              {onViewChart && <button type="button" className="mt-3 min-h-11 rounded-lg border px-3 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }} onClick={() => onViewChart(timeframe)}>View {meta.label} chart</button>}
              <details className="mt-3 rounded-lg border p-2.5 text-xs leading-5" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                <summary className="min-h-6 cursor-pointer font-semibold" style={{ color: levels.validation?.status === "CHECKS_PASSED" ? "var(--accent-up-text)" : "var(--warning-text)" }}>Level checks · {humanize(levels.validation?.status ?? "PENDING")}</summary>
                <div className="mt-2 space-y-2">
                  <p>{levels.validation ? `${levels.validation.zones_checked} zones and ${levels.validation.source_candles_checked} source-candle references checked against this snapshot.` : "Refresh this saved report to run calculation checks."}</p>
                  <p>Checks cover source prices, confirmation times, zone boundaries, buffered breaks and retest timing. External indicator comparison is not yet verified.</p>
                  {levels.validation?.errors.length ? <p role="status">Calculation mismatch: affected levels are withheld.</p> : null}
                  {levels.validation?.warnings.length ? <p>Review notes: {levelReviewNotes(levels.validation.warnings).join("; ")}.</p> : null}
                </div>
              </details>
              <div className="mt-auto pt-4">
                <details className="border-t pt-3" style={{ borderColor: "var(--border)" }}>
                  <summary className="cursor-pointer text-[10px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>Structure, momentum & evidence</summary>
                  <div className="mt-3 space-y-2 text-[11px] leading-4" style={{ color: "var(--text-secondary)" }}>
                    <p>Trend: {humanize(trend?.state)}{trend?.health ? ` · ${humanize(trend.health.state)}` : ""}. Structure: {humanize(structure?.external?.state)}{structure?.internal ? ` · internal ${humanize(structure.internal.state)}` : ""}.</p>
                    <p>Next major support: {range(levels.next_major_support)}. Next major resistance: {range(levels.next_major_resistance)}.</p>
                    <p>Liquidity: {liquidity?.event ? `${humanize(liquidity.event.direction)} sweep · ${humanize(liquidity.event.lifecycle)} · pool ${price(liquidity.lower)}–${price(liquidity.upper)}` : "No confirmed sweep in this timeframe"}.</p>
                    <p>Candle: {candle}. Compression: {compression}. RSI {number(momentum?.rsi14)?.toFixed(1) ?? "—"} · {humanize(momentum?.momentum_state)} · {humanize(velocity?.pace)}.</p>
                    <p>
                      Chart pattern: {chartPattern
                        ? `${humanize(chartPattern.kind)} · ${humanize(chartPattern.state)} · expected ${humanize(chartPattern.expected_direction)}`
                        : chartPatterns?.reason ?? "No mature classical pattern"}.
                    </p>
                    {chartPatterns && chartPatterns.patterns.length > 1 && (
                      <p>
                        Also detected: {chartPatterns.patterns.slice(1, 4).map((item) => `${humanize(item.kind)} (${humanize(item.state)})`).join(" · ")}
                        {chartPatterns.patterns.length > 4 ? ` · +${chartPatterns.patterns.length - 4} more` : ""}.
                      </p>
                    )}
                    {chartPattern && (
                      <p>
                        Pattern boundaries: above {price(chartPattern.breakout_above)} / below {price(chartPattern.breakdown_below)}.
                        {chartPattern.projection_target ? ` Measured-move reference ${price(chartPattern.projection_target)}.` : ""} Pattern evidence does not authorize a trade.
                      </p>
                    )}
                    {livePattern && (
                      <p>
                        Live current candle ({number(livePattern.completion_ratio) === null ? "—" : `${Math.round(number(livePattern.completion_ratio)! * 100)}%`} complete): {humanize(livePattern.state)}. {livePattern.message}
                      </p>
                    )}
                    <p>Velocity: {humanize(velocity?.direction)} · {humanize(velocity?.path_quality)} · {number(velocity?.velocity_atr_per_bar)?.toFixed(2) ?? "—"} ATR/bar.</p>
                    <p>Volatility: {humanize(volatility?.volatility_regime)} · ATR {number(volatility?.atr_percent)?.toFixed(2) ?? "—"}%.</p>
                    {formation?.primary_pattern?.evidence.slice(0, 2).map((item) => <p key={item}>• {item}</p>)}
                    {liquidity?.event && <p>Swept at {compactDate(liquidity.event.swept_at)} · reference {price(liquidity.reference_price)}.</p>}
                  </div>
                </details>
              </div>
            </GlassCard>
          );
        })}
      </div>
    </section>
  );
}
