import { GlassCard } from "@/components/ui/GlassCard";
import type { HistoricalLaneValidation } from "@/types/research-v2";

function label(value: string) {
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function HistoricalValidationCard({ validations }: { validations?: HistoricalLaneValidation[] }) {
  if (!validations?.length) return null;
  return (
    <GlassCard className="p-4" aria-labelledby="historical-validation-title">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em]" style={{ color: "var(--accent-up-text)" }}>Confirmed-candle audit</p>
          <h2 id="historical-validation-title" className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>Historical setup outcome</h2>
        </div>
        <span className="text-[10px]" style={{ color: "var(--text-secondary)" }}>No intrabar assumptions</span>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {validations.map((item) => (
          <div key={item.timeframe} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
            <div className="flex items-center justify-between gap-2"><strong className="text-sm" style={{ color: "var(--text-primary)" }}>{item.timeframe}</strong><span className="text-[10px] font-bold uppercase tracking-wider" style={{ color: item.outcome === "TARGET_HIT" ? "var(--accent-up-text)" : item.outcome === "STOP_HIT" ? "var(--down-text)" : "var(--warning-text)" }}>{label(item.outcome)}</span></div>
            <p className="mt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>{item.family ? `${label(item.family)} · ${item.direction ?? "—"}` : "No released plan"}</p>
            <p className="mt-2 text-xs leading-4" style={{ color: "var(--text-secondary)" }}>{item.note}</p>
          </div>
        ))}
      </div>
    </GlassCard>
  );
}
