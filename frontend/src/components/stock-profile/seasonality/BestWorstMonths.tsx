import type { SeasonalityMonth } from "@/types/stock-profile";

function MonthRow({ month }: { month: SeasonalityMonth }) {
  const color = month.avg_return >= 0 ? "var(--accent-up-text)" : "var(--down-text)";
  return (
    <div className="flex items-center justify-between border-b py-1.5 text-sm last:border-b-0" style={{ borderColor: "var(--border)" }}>
      <span style={{ color: "var(--text-primary)" }}>{month.month_name}</span>
      <span style={{ color, fontWeight: 500 }}>
        {month.avg_return >= 0 ? "+" : ""}
        {month.avg_return.toFixed(1)}% · Win {month.win_rate.toFixed(0)}%
      </span>
    </div>
  );
}

function MonthList({ title, months }: { title: string; months: SeasonalityMonth[] }) {
  return (
    <div className="rounded-xl border p-3.5" style={{ borderColor: "var(--border)" }}>
      <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {title}
      </div>
      <div className="mt-1.5">
        {months.map((m) => (
          <MonthRow key={m.month} month={m} />
        ))}
      </div>
    </div>
  );
}

export function BestWorstMonths({ best, worst }: { best: SeasonalityMonth[]; worst: SeasonalityMonth[] }) {
  if (best.length === 0 || worst.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough months with history yet.
      </p>
    );
  }
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <MonthList title="Best months" months={best} />
      <MonthList title="Worst months" months={worst} />
    </div>
  );
}
