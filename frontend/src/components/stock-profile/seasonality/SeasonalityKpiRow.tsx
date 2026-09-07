import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { SeasonalBias, SeasonalityCurrentMonth } from "@/types/stock-profile";

const BIAS_TONE: Record<SeasonalBias, BadgeTone> = { BULLISH: "up", BEARISH: "down", NEUTRAL: "neutral" };
const BIAS_LABEL: Record<SeasonalBias, string> = { BULLISH: "Bullish", BEARISH: "Bearish", NEUTRAL: "Neutral" };

const CONFIDENCE_TONE: Record<SeasonalityCurrentMonth["confidence_label"], BadgeTone> = {
  Strong: "up",
  Moderate: "neutral",
  Weak: "dim",
  "Very Weak": "down",
};

function KpiCell({ label, value, sublabel }: { label: string; value: string; sublabel?: { text: string; tone: BadgeTone } }) {
  return (
    <div className="min-w-0">
      <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {label}
      </div>
      <div className="mt-1 text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        {value}
      </div>
      {sublabel && (
        <div className="mt-1">
          <Badge tone={sublabel.tone}>{sublabel.text}</Badge>
        </div>
      )}
    </div>
  );
}

export function SeasonalityKpiRow({ data }: { data: SeasonalityCurrentMonth }) {
  const volatility =
    data.volatility_std !== null ? `±${data.volatility_std.toFixed(1)}%` : "—";
  const volatilityRange =
    data.volatility_min !== null && data.volatility_max !== null
      ? `${data.volatility_min.toFixed(1)}% to ${data.volatility_max.toFixed(1)}%`
      : undefined;

  return (
    <div className="grid grid-cols-6 gap-3">
      <KpiCell
        label={`${data.month_name} Bias`}
        value={BIAS_LABEL[data.bias]}
        sublabel={{ text: "current month", tone: BIAS_TONE[data.bias] }}
      />
      <KpiCell
        label="Avg Return"
        value={data.avg_return !== null ? `${data.avg_return >= 0 ? "+" : ""}${data.avg_return.toFixed(2)}%` : "—"}
        sublabel={data.years > 0 ? { text: `over ${data.years} years`, tone: "dim" } : undefined}
      />
      <KpiCell
        label="Win Rate"
        value={data.win_rate !== null ? `${data.win_rate.toFixed(0)}%` : "—"}
        sublabel={{
          text: "positive months",
          tone: data.win_rate !== null && data.win_rate >= 60 ? "up" : data.win_rate !== null && data.win_rate <= 40 ? "down" : "neutral",
        }}
      />
      <KpiCell
        label="Confidence"
        value={`${data.confidence_score}/100`}
        sublabel={{ text: data.confidence_label, tone: CONFIDENCE_TONE[data.confidence_label] }}
      />
      <KpiCell label="Volatility" value={volatility} sublabel={volatilityRange ? { text: volatilityRange, tone: "dim" } : undefined} />
      <KpiCell label="Data Years" value={String(data.years)} sublabel={{ text: "history depth", tone: "neutral" }} />
    </div>
  );
}
