import type { FundamentalsInfo, PriceInfo, SectorInfo } from "@/types/stock-profile";

function fmtRupee(value: number | null): string {
  return value !== null ? `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}` : "—";
}

// Compact visual range bar replacing separate 52W High/Low fields — a
// marker shows where price currently sits between the two, values
// labeled at each end, all still inline so it matches the other single-
// line fields in the strip.
function RangeField({ low, high, price, sessions }: { low: number; high: number; price: number; sessions?: number }) {
  const pct = high > low ? Math.min(1, Math.max(0, (price - low) / (high - low))) * 100 : 50;
  return (
    <div className="flex shrink-0 items-center gap-1.5 whitespace-nowrap pl-3" style={{ borderLeft: "1px solid var(--border)" }}>
      <span className="text-[9px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {sessions !== undefined && sessions < 252 ? "Since listing" : "52W Range"}
      </span>
      <span className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
        ₹{low.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
      </span>
      <div className="relative h-1 w-14 rounded-full" style={{ backgroundColor: "var(--border)" }}>
        <div
          className="absolute top-1/2 h-2.5 w-2.5 rounded-full border-2"
          style={{ left: `${pct}%`, transform: "translate(-50%, -50%)", backgroundColor: "var(--accent-up-text)", borderColor: "var(--surface)" }}
        />
      </div>
      <span className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
        ₹{high.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
      </span>
    </div>
  );
}

function Field({
  label,
  value,
  first = false,
  truncate = false,
}: {
  label: string;
  value: React.ReactNode;
  first?: boolean;
  truncate?: boolean;
}) {
  return (
    <div
      className="flex shrink-0 items-baseline gap-1 whitespace-nowrap pl-3"
      style={{ borderLeft: first ? "none" : "1px solid var(--border)" }}
      title={truncate && typeof value === "string" ? value : undefined}
    >
      <span className="text-[9px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {label}
      </span>
      <span
        className={`text-xs font-medium ${truncate ? "max-w-[140px] truncate" : ""}`}
        style={{ color: "var(--text-primary)" }}
      >
        {value}
      </span>
    </div>
  );
}

export function StatStrip({
  price,
  sector,
  fundamentals,
}: {
  price: PriceInfo;
  sector: SectorInfo;
  fundamentals: FundamentalsInfo;
}) {
  return (
    <div className="flex items-baseline gap-2 overflow-x-auto">
      <Field first label="Open" value={fmtRupee(price.open)} />
      <Field label="High" value={fmtRupee(price.high)} />
      <Field label="Low" value={fmtRupee(price.low)} />
      <Field label="Close" value={fmtRupee(price.close)} />
      <Field label="Prev Close" value={fmtRupee(price.prev_close)} />
      <RangeField low={price.low_52w} high={price.high_52w} price={price.close} sessions={price.history_sessions} />
      <Field label="Sector" value={sector.sector ?? "—"} truncate />
      <Field label="Mkt Cap" value={fundamentals.market_cap_str ?? "—"} />
      <Field label="P/E" value={fundamentals.pe_ratio !== null ? fundamentals.pe_ratio.toFixed(2) : "—"} />
    </div>
  );
}
