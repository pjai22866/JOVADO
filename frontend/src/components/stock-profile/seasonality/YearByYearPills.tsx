import type { YearByYear } from "@/types/stock-profile";

function YearPill({ year, retPct }: { year: number; retPct: number }) {
  const up = retPct >= 0;
  return (
    <div
      className="flex w-full flex-col items-center rounded-xl border px-3 py-2"
      style={{
        borderColor: `color-mix(in srgb, ${up ? "var(--accent-up)" : "var(--down)"} 30%, var(--border))`,
        backgroundColor: `color-mix(in srgb, ${up ? "var(--accent-up)" : "var(--down)"} 8%, transparent)`,
      }}
    >
      <span className="text-[10px] font-medium" style={{ color: "var(--text-secondary)" }}>
        {year}
      </span>
      <span className="mt-0.5 text-sm font-semibold" style={{ color: up ? "var(--accent-up-text)" : "var(--down-text)" }}>
        {up ? "+" : ""}
        {retPct.toFixed(1)}%
      </span>
    </div>
  );
}

export function YearByYearPills({ data }: { data: YearByYear | null }) {
  if (!data) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough years of history for {"this month"} yet.
      </p>
    );
  }

  return (
    <div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs" style={{ color: "var(--text-secondary)" }}>
        <span>
          Positive: <strong style={{ color: "var(--accent-up-text)" }}>{data.positive_years}</strong> years
        </span>
        <span>
          Negative: <strong style={{ color: "var(--down-text)" }}>{data.negative_years}</strong> years
        </span>
        <span>
          Recent streak: <strong style={{ color: "var(--text-primary)" }}>{data.recent_streak} consecutive positive</strong>
        </span>
        <span>
          Max: <strong style={{ color: "var(--accent-up-text)" }}>+{data.max.toFixed(1)}%</strong>
        </span>
        <span>
          Min: <strong style={{ color: "var(--down-text)" }}>{data.min.toFixed(1)}%</strong>
        </span>
      </div>

      {/* Grid with a column count matching the actual year count, not
          flex-wrap: same fix as the A/D calendar and the heatmap — a
          fixed-width flex row leaves empty space whenever the count
          (11 years here) doesn't divide evenly. */}
      <div className="mt-3 grid gap-2" style={{ gridTemplateColumns: `repeat(${data.years.length}, minmax(0, 1fr))` }}>
        {data.years.map((y) => (
          <YearPill key={y.year} year={y.year} retPct={y.ret_pct} />
        ))}
      </div>
    </div>
  );
}
