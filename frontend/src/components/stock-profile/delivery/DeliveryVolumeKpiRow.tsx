import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { DeliveryVolumeKpiRow as KpiRowData, MarketParticipation } from "@/types/stock-profile";

function toneFor(label: string): BadgeTone {
  const l = label.toLowerCase();
  if (l.includes("shock") || l.includes("extreme") || l.includes("spike") || l.includes("rising") || l.includes("above")) return "up";
  if (l.includes("well below") || l.includes("very low") || l.includes("falling") || l.includes("dry")) return "down";
  if (l.includes("unavailable")) return "dim";
  return "neutral";
}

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

export function DeliveryVolumeKpiRow({ data, participation }: { data: KpiRowData; participation: MarketParticipation | null }) {
  const volume = participation?.delivery.regular_volume_ratio;
  return (
    <>
    {participation?.settlement?.regime === "T2T" && <p className="mb-3 text-sm" style={{ color: "var(--warning-text)" }}>T2T · {participation.settlement.series}: delivery is mandatory. Percentage-based strength signals do not apply; use quantity and volume.</p>}
    {participation?.settlement?.baseline_comparable === false && <p className="mb-3 text-sm" style={{ color: "var(--text-secondary)" }}>Comparable delivery baseline pending after a settlement-series change or incomplete dated coverage.</p>}
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-8">
      <KpiCell label="Latest Delivery" value={data.today_deliv !== null ? `${data.today_deliv}%` : "—"} />
      <KpiCell label="21d Avg Delivery" value={data.avg_21d_deliv !== null ? `${data.avg_21d_deliv}%` : "—"} />
      <KpiCell
        label="Delivery Shock vs weighted 20D"
        value={data.delivery_shock.ratio !== null ? `${data.delivery_shock.ratio}x` : "—"}
        sublabel={{ text: data.delivery_shock.label, tone: toneFor(data.delivery_shock.label) }}
      />
      <KpiCell
        label="Weekly Delivery %"
        value={data.weekly_deliv_pct.deliv_pct !== null ? `${data.weekly_deliv_pct.deliv_pct}%` : "—"}
        sublabel={{ text: data.weekly_deliv_pct.label, tone: toneFor(data.weekly_deliv_pct.label) }}
      />
      <KpiCell
        label="Dry-Up"
        value={`${data.dry_up.consecutive_days}d`}
        sublabel={data.dry_up.is_active ? { text: "Active", tone: "down" } : { text: "Inactive", tone: "dim" }}
      />
      <KpiCell
        label="Deliv Trend (5v15)"
        value={data.delivery_trend_5v15.label}
        sublabel={{ text: data.delivery_trend_5v15.trend, tone: toneFor(data.delivery_trend_5v15.label) }}
      />
      <KpiCell
        label="Delivery Staircase"
        value={data.delivery_staircase.active ? `${data.delivery_staircase.days}d` : "—"}
        sublabel={
          data.delivery_staircase.active
            ? { text: data.delivery_staircase.read ?? "Active", tone: data.delivery_staircase.read === "Accumulation" ? "up" : "neutral" }
            : { text: "Inactive", tone: "dim" }
        }
      />
      <KpiCell
        label="Traded Volume vs 20D"
        value={volume == null ? "—" : `${volume.toFixed(2)}×`}
      />
    </div>
    </>
  );
}
