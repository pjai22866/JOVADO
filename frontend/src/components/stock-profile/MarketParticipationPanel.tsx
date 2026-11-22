"use client";

import { GlassCard } from "@/components/ui/GlassCard";
import { Badge } from "@/components/ui/Badge";
import { finite } from "@/lib/research-snapshot";
import type { MarketParticipation, MarketParticipationObservation } from "@/types/stock-profile";

const OBSERVATION_COPY: Record<MarketParticipationObservation, { label: string; tone: "up" | "warning" | "down" | "dim"; description: string }> = {
  POTENTIAL_ACCUMULATION: {
    label: "Potential accumulation",
    tone: "warning",
    description: "Delivery and OBV are supportive while price is quiet. Volume still needs confirmation.",
  },
  ACCUMULATION_CONFIRMED: {
    label: "Accumulation confirmed",
    tone: "up",
    description: "Price, delivery, volume and OBV are participating together.",
  },
  DISTRIBUTION_WARNING: {
    label: "Distribution warning",
    tone: "down",
    description: "Price weakness, delivery participation and falling OBV need careful review.",
  },
  RALLY_WITHOUT_PARTICIPATION: {
    label: "Rally without participation",
    tone: "warning",
    description: "Price has advanced but delivery participation and OBV are not supporting the move.",
  },
  SPECULATIVE_CHURN: {
    label: "Speculative churn",
    tone: "warning",
    description: "Volume expanded while delivery participation remained below this stock’s own normal level.",
  },
  NEUTRAL: {
    label: "No strong participation signal",
    tone: "dim",
    description: "The available price, delivery, volume and OBV inputs do not form a strong shared observation.",
  },
  UNAVAILABLE: {
    label: "Participation data unavailable",
    tone: "dim",
    description: "A current delivery observation cannot be calculated from the stored data.",
  },
};

function formatPercent(value: number | null, digits = 1) {
  if (value === null) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(digits)}%`;
}

function formatRatio(value: number | null) {
  return value === null ? "—" : `${value.toFixed(2)}×`;
}

function formatCrore(value: number | null) {
  if (value === null) return "—";
  return `₹${(value / 10_000_000).toFixed(value >= 100_000_000 ? 0 : 1)}Cr`;
}

function dateLabel(value: string | null) {
  if (!value) return "—";
  const [year, month, day] = value.split("-");
  return year && month && day ? `${day}-${month}-${year.slice(-2)}` : value;
}

function toneForTrend(trend: string) {
  if (trend === "RISING") return "var(--accent-up-text)";
  if (trend === "FALLING") return "var(--down-text)";
  if (trend === "FLAT" || trend === "STABLE" || trend === "NORMAL") return "var(--warning-text)";
  return "var(--text-secondary)";
}

function SignalMetric({ label, value, note, trend }: { label: string; value: string; note: string; trend: string }) {
  return (
    <div className="min-h-28 rounded-xl border p-3" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface-raised)" }}>
      <p className="text-[11px] font-semibold uppercase tracking-[0.12em]" style={{ color: "var(--text-secondary)" }}>{label}</p>
      <p className="mt-2 text-base font-bold" style={{ color: toneForTrend(trend) }}>{value}</p>
      <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{note}</p>
    </div>
  );
}

function breadthValue(item: { count: number; covered: number }) {
  return item.covered ? `${item.count}/${item.covered}` : "—";
}

function IndexBreadthCard({ label, snapshot }: { label: string; snapshot: MarketParticipation["index_context"]["market"] }) {
  const unavailable = snapshot.status === "UNAVAILABLE";
  const headline = unavailable ? "Waiting for snapshot" : snapshot.status === "COMPLETE" ? "Complete coverage" : "Partial coverage";
  return <div className="rounded-xl border p-3" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface-raised)" }}>
    <div className="flex items-baseline justify-between gap-2"><p className="text-[11px] font-semibold uppercase tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>{label}</p><span className="text-[10px] font-bold" style={{ color: unavailable ? "var(--text-secondary)" : snapshot.status === "COMPLETE" ? "var(--accent-up-text)" : "var(--warning-text)" }}>{snapshot.status}</span></div>
    <p className="mt-2 text-sm font-bold" style={{ color: "var(--text-primary)" }}>{headline}</p>
    {unavailable ? <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{snapshot.reason}</p> : <>
      <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
        <IndexBreadthLine label="Delivery rising" value={breadthValue(snapshot.breadth.delivery_rising)} />
        <IndexBreadthLine label="OBV rising" value={breadthValue(snapshot.breadth.obv_rising)} />
        <IndexBreadthLine label="Volume expanded" value={breadthValue(snapshot.breadth.volume_expansion)} />
        <IndexBreadthLine label="Seasonal positive" value={breadthValue(snapshot.breadth.seasonality_positive)} />
      </div>
      <p className="mt-3 text-[11px]" style={{ color: "var(--text-secondary)" }}>Data through {dateLabel(snapshot.data_as_of)} · counts are covered constituents only.</p>
    </>}
  </div>;
}

function IndexBreadthLine({ label, value }: { label: string; value: string }) {
  return <div><p style={{ color: "var(--text-secondary)" }}>{label}</p><p className="mt-0.5 font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{value}</p></div>;
}

function LoadingPanel() {
  return (
    <GlassCard>
      <div className="animate-pulse space-y-4">
        <div className="h-4 w-44 rounded" style={{ backgroundColor: "var(--surface-raised)" }} />
        <div className="h-8 w-72 rounded" style={{ backgroundColor: "var(--surface-raised)" }} />
        <div className="grid gap-3 sm:grid-cols-4">{[0, 1, 2, 3].map((index) => <div key={index} className="h-28 rounded-xl" style={{ backgroundColor: "var(--surface-raised)" }} />)}</div>
      </div>
    </GlassCard>
  );
}

export function MarketParticipationPanel({
  data,
  loading,
  error,
  detailed = false,
  onOpenDetails,
}: {
  data: MarketParticipation | null;
  loading: boolean;
  error: string | null;
  detailed?: boolean;
  onOpenDetails?: () => void;
}) {
  if (loading) return <LoadingPanel />;

  if (error || !data) {
    return (
      <GlassCard>
        <p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>Market Participation</p>
        <p className="mt-2 text-sm leading-6" style={{ color: "var(--down-text)" }}>{error ?? "Participation data could not be loaded."}</p>
      </GlassCard>
    );
  }

  const isT2T = data.settlement?.regime === "T2T";
  const observation = isT2T ? { ...OBSERVATION_COPY.NEUTRAL, label: "T2T · mandatory delivery", description: data.settlement?.note ?? "Percentage signals are not applicable; review quantity and volume." } : OBSERVATION_COPY[data.signal.observation];
  const unavailable = data.status !== "READY";
  const lastFive = data.sparkline.slice(-5);
  const priceNote = data.price.change_20d_pct === null ? "20D price context unavailable" : `20D move ${formatPercent(data.price.change_20d_pct)}`;
  const deliveryNote = isT2T ? "Percentage strength signals do not apply" : data.settlement?.baseline_comparable === false ? "Comparable settlement baseline pending" : data.delivery.five_vs_20d === null ? "Own 20D baseline unavailable" : `5D vs own 20D ${formatRatio(data.delivery.five_vs_20d)}`;
  const volume = finite(data.delivery.regular_volume_ratio);
  const obvNote = data.obv.divergence === "NONE" ? "No price / OBV divergence" : `${data.obv.divergence.toLowerCase()} divergence`;

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.15em]" style={{ color: "var(--accent-up-text)" }}>Market Participation</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <h2 className="font-[family-name:var(--font-heading)] text-xl font-bold" style={{ color: "var(--text-primary)" }}>{observation.label}</h2>
            <Badge tone={unavailable ? "dim" : observation.tone}>{unavailable ? data.status : "RESEARCH OBSERVATION"}</Badge>
          </div>
          <p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>{unavailable ? (data.reason ?? observation.description) : observation.description}</p>
        </div>
        <div className="rounded-xl border px-4 py-3 text-right" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface-raised)" }}>
          <p className="text-[11px] font-semibold uppercase tracking-[0.1em]" style={{ color: "var(--text-secondary)" }}>Evidence strength</p>
          <p className="mt-1 text-xl font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>
            {data.confidence.level === "INSUFFICIENT" ? "—" : data.confidence.level}
          </p>
          <p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
            {data.agreement.aligned > 0 ? `${data.agreement.aligned} / ${data.agreement.total} inputs align` : "watch the evidence"}
          </p>
        </div>
      </div>

      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <SignalMetric label="Price trend" value={data.price.trend.replaceAll("_", " ")} note={priceNote} trend={data.price.trend} />
        <SignalMetric label="Delivery" value={data.delivery.trend.replaceAll("_", " ")} note={deliveryNote} trend={data.delivery.trend} />
        <SignalMetric label="Traded volume vs 20D" value={volume == null ? "Unavailable" : `${volume.toFixed(2)}×`} note="Fixed prior 20 regular sessions" trend="STABLE" />
        <SignalMetric label="OBV" value={data.obv.trend.replaceAll("_", " ")} note={obvNote} trend={data.obv.trend} />
      </div>

      <section className="mt-4 border-t pt-4" aria-label="Index constituent context" style={{ borderColor: "var(--border-default)" }}>
        <div className="flex flex-wrap items-baseline justify-between gap-2"><div><p className="text-[11px] font-semibold uppercase tracking-[.15em]" style={{ color: "var(--accent-up-text)" }}>Index constituent context</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>A shared daily snapshot. It compares the stock with market and sector breadth without changing the stock observation.</p></div></div>
        <div className="mt-3 grid gap-3 lg:grid-cols-2"><IndexBreadthCard label="Nifty 50" snapshot={data.index_context.market} /><IndexBreadthCard label="Mapped sector" snapshot={data.index_context.sector} /></div>
      </section>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t pt-4" style={{ borderColor: "var(--border-default)" }}>
        <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{data.settlement?.percentage_signal_applicable === false ? data.settlement.note : data.signal.note} Volume / OBV through {dateLabel(data.price_data_as_of)}. Delivery last published {dateLabel(data.data_as_of)}.</p>
        {!detailed && onOpenDetails ? <button type="button" onClick={onOpenDetails} className="min-h-11 rounded-lg border px-4 text-sm font-semibold focus-visible:outline focus-visible:outline-2" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>Open Delivery &amp; Flow details</button> : null}
      </div>

      {detailed && (
        <div className="mt-5 border-t pt-5" style={{ borderColor: "var(--border-default)" }}>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div><h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold">Evidence behind this observation</h3><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{isT2T ? "Historical published delivery readings are retained below. Current T2T percentage fields may be unavailable and do not confirm accumulation." : "The last five published delivery readings are retained with their dates. Comparison baselines require complete fixed regular-session windows."}</p></div>
            <p className="text-sm font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>Liquidity · {formatCrore(data.liquidity.avg_turnover_20d)} / day</p>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-5">
            {lastFive.length ? lastFive.map((point) => <div key={point.date} className="rounded-lg border p-3" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs" style={{ color: "var(--text-secondary)" }}>{dateLabel(point.date)}</p><p className="mt-1 font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{point.deliv_pct.toFixed(1)}%</p><p className="mt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>Delivery</p></div>) : <p className="text-sm" style={{ color: "var(--text-secondary)" }}>No delivery history is available.</p>}
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-3">
            <SignalMetric label="Delivery staircase" value={data.staircase.active ? `${data.staircase.days} days` : "Not active"} note={data.staircase.active ? (data.staircase.read ?? "Sustained delivery pattern") : "No sustained stepped delivery rise"} trend={data.staircase.active ? "RISING" : "STABLE"} />
            <SignalMetric label="Volume dry-up" value={data.dry_up.is_active ? `${data.dry_up.consecutive_days} days` : "Not active"} note={data.dry_up.is_active ? `Below ${Math.round(data.dry_up.threshold_ratio * 100)}% of its prior 20D baseline` : "No current contraction sequence"} trend={data.dry_up.is_active ? "FALLING" : "STABLE"} />
            <SignalMetric label="OBV pattern" value={data.obv.divergence === "NONE" ? "No divergence" : `${data.obv.divergence} divergence`} note={data.obv.description} trend={data.obv.divergence === "BULLISH" ? "RISING" : data.obv.divergence === "BEARISH" ? "FALLING" : data.obv.trend} />
          </div>
        </div>
      )}
    </GlassCard>
  );
}
