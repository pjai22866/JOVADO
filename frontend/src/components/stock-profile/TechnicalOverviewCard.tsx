import { GlassCard } from "@/components/ui/GlassCard";

const SUMMARY_FIELDS = [
  ["Weekly trend", "Await JOVADO engine"],
  ["Daily trend", "Await JOVADO engine"],
  ["1H trend", "History-dependent"],
  ["Momentum", "Await RSI / velocity"],
] as const;

export function TechnicalOverviewCard() {
  return (
    <GlassCard>
      <h2 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        Technical
      </h2>
      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {SUMMARY_FIELDS.map(([label, value]) => (
          <div key={label} className="border-l pl-4 first:border-l-0 first:pl-0" style={{ borderColor: "var(--border)" }}>
            <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
              {label}
            </div>
            <div className="mt-1 text-sm font-medium" style={{ color: "var(--text-primary)" }}>
              {value}
            </div>
          </div>
        ))}
      </div>
      <p className="mt-4 border-t pt-3 text-xs" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
        Closed and forming candles will be labelled separately. Delivery and seasonality remain in their dedicated tabs.
      </p>
    </GlassCard>
  );
}
