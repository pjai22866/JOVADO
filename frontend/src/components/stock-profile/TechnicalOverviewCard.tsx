import { GlassCard } from "@/components/ui/GlassCard";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { DeliveryInfo, LegacyVerdict, SeasonalityMonth, TrendInfo, Verdict } from "@/types/stock-profile";

// Distinct from TechnicalSummaryCard (Market Structure/RSI/OBV/ADX/S-R,
// lives in the chart row's toggle card) — this one is the multi-
// timeframe trend + legacy-verdict-second-opinion card between the hero
// and the chart row.

const TREND_LABEL: Record<string, string> = { UP: "Uptrend", DOWN: "Downtrend", SIDEWAYS: "Sideways" };
const TREND_TONE: Record<string, BadgeTone> = { UP: "up", DOWN: "down", SIDEWAYS: "neutral" };
const BULLBEAR_TONE: Record<string, BadgeTone> = { BULLISH: "up", BEARISH: "down" };
const MOMENTUM_TONE: Record<string, BadgeTone> = {
  VERY_HIGH: "up",
  HIGH: "up",
  MODERATE: "neutral",
  LOW: "dim",
  VERY_LOW: "dim",
};

function TrendField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {label}
      </div>
      <div className="mt-1">{children}</div>
    </div>
  );
}

function legacyColor(verdict: string | undefined): string {
  if (!verdict) return "var(--text-secondary)";
  if (verdict.includes("BULLISH")) return "var(--accent-up-text)";
  if (verdict.includes("BEARISH")) return "var(--down-text)";
  return "var(--text-secondary)";
}

// combined.label uses its own vocabulary ("Strong Uptrend", "Downtrend",
// "Pullback in Uptrend", ...) rather than BULLISH/BEARISH, so it needs
// its own color mapping rather than reusing legacyColor's substring check.
const COMBINED_TONE: Record<string, string> = {
  "Strong Uptrend": "var(--accent-up-text)",
  "Watch for Entry": "var(--accent-up-text)",
  Downtrend: "var(--down-text)",
  "Counter-Trend Bounce": "var(--down-text)",
  "Pullback in Uptrend": "var(--text-secondary)",
  "No Clear Edge": "var(--text-secondary)",
};

export function TechnicalOverviewCard({
  trend,
  hourlyTrend,
  verdict,
  legacyVerdict,
  delivery,
  seasonality,
}: {
  trend: TrendInfo;
  hourlyTrend: TrendInfo | null;
  verdict: Verdict | null;
  legacyVerdict: LegacyVerdict;
  delivery: DeliveryInfo;
  seasonality: SeasonalityMonth[];
}) {
  const weekly = verdict?.weekly_analysis?.weekly_trend;
  const momentum = verdict?.trend_efficiency;

  const currentMonth = new Date().getMonth() + 1;
  const seasonMonth = seasonality.find((m) => m.month === currentMonth);

  const { daily: ld, weekly: lw, combined } = legacyVerdict;

  return (
    <GlassCard>
      <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        Technical
      </h3>

      {/* Row 1: multi-timeframe trend + momentum */}
      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <TrendField label="Weekly trend">
          {weekly ? <Badge tone={BULLBEAR_TONE[weekly] ?? "dim"}>{weekly}</Badge> : <Badge tone="dim">—</Badge>}
        </TrendField>
        <TrendField label="Daily trend">
          {trend.direction ? (
            <Badge tone={TREND_TONE[trend.direction]}>{TREND_LABEL[trend.direction]}</Badge>
          ) : (
            <Badge tone="dim">—</Badge>
          )}
        </TrendField>
        <TrendField label="1H trend">
          {hourlyTrend?.direction ? (
            <Badge tone={TREND_TONE[hourlyTrend.direction]}>{TREND_LABEL[hourlyTrend.direction]}</Badge>
          ) : (
            <span title="F&O-eligible symbols only">
              <Badge tone="dim">—</Badge>
            </span>
          )}
        </TrendField>
        <TrendField label="Momentum">
          {momentum ? (
            <Badge tone={MOMENTUM_TONE[momentum.grade] ?? "dim"}>
              {momentum.direction} · {momentum.grade.replace(/_/g, " ")}
            </Badge>
          ) : (
            <Badge tone="dim">—</Badge>
          )}
        </TrendField>
      </div>

      {/* Row 2: legacy dual-timeframe verdict — a second opinion,
          separate from the Smart Engine signal above. */}
      <div className="mt-4 border-t pt-3 text-xs" style={{ borderColor: "var(--border)" }}>
        <span className="mr-1.5 text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
          Legacy verdict
        </span>
        {ld && lw ? (
          <span style={{ color: "var(--text-secondary)" }}>
            Daily: <span style={{ color: legacyColor(ld.verdict), fontWeight: 500 }}>{ld.verdict}</span> ADX14:
            {ld.adx14 ?? "—"} · Weekly: <span style={{ color: legacyColor(lw.verdict), fontWeight: 500 }}>{lw.verdict}</span>{" "}
            ADX14:{lw.adx14 ?? "—"} ·{" "}
            <span style={{ color: COMBINED_TONE[combined.label] ?? "var(--text-secondary)", fontWeight: 500 }}>{combined.label}</span>
          </span>
        ) : (
          <span style={{ color: "var(--text-secondary)" }}>— not enough history</span>
        )}
      </div>

      {/* Row 3: brief delivery + seasonality summary — the full mini-
          cards at the bottom of the page carry the detail. */}
      <div className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>
        Delivery: {delivery.institutional.grade.replace(/_/g, " ").toLowerCase()}
        {delivery.today_pct !== null && delivery.avg_20d !== null && (
          <>
            , {delivery.today_pct.toFixed(0)}% today ({delivery.avg_20d.toFixed(0)}% 20d avg)
          </>
        )}
        {" · "}
        {seasonMonth ? (
          <>
            Seasonality: {seasonMonth.avg_return >= 0 ? "+" : ""}
            {seasonMonth.avg_return.toFixed(1)}% avg, {seasonMonth.win_rate.toFixed(0)}% win rate ({seasonMonth.years} yrs)
          </>
        ) : (
          "Seasonality: not enough history"
        )}
      </div>
    </GlassCard>
  );
}
