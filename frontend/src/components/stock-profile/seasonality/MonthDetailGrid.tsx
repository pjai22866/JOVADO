import type { SeasonalityMonth } from "@/types/stock-profile";

// Color-only treatment: dark surface background always, no intensity-tinted
// fills — the sign reads entirely from border + text color instead.
function borderColorFor(avgReturn: number): string {
  if (avgReturn > 0) return "var(--accent-up)";
  if (avgReturn < 0) return "var(--down)";
  return "var(--border)";
}

function valueColor(avgReturn: number): string {
  if (avgReturn > 0) return "var(--accent-up-text)";
  if (avgReturn < 0) return "var(--down-text)";
  return "var(--text-primary)";
}

export function MonthDetailGrid({ months, currentMonth }: { months: SeasonalityMonth[]; currentMonth: number }) {
  if (months.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough seasonality history yet.
      </p>
    );
  }

  const sorted = [...months].sort((a, b) => a.month - b.month);

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {sorted.map((m) => {
        const isCurrent = m.month === currentMonth;
        const arrow = m.avg_return > 0 ? "▲" : m.avg_return < 0 ? "▼" : "—";
        const winTone = m.win_rate >= 60 ? "var(--accent-up-text)" : m.win_rate <= 40 ? "var(--down-text)" : "var(--text-secondary)";
        return (
          <div
            key={m.month}
            className="rounded-xl border p-3.5 text-center"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: isCurrent ? "var(--accent-peak)" : borderColorFor(m.avg_return),
              borderWidth: isCurrent ? 2 : 1,
            }}
          >
            <div className="flex items-center justify-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
              {m.month_name}
              {isCurrent && (
                <span className="rounded px-1.5 py-0.5 text-[9px] font-semibold" style={{ backgroundColor: "var(--accent-peak)", color: "var(--bg)" }}>
                  NOW
                </span>
              )}
            </div>
            <div className="mt-1.5 text-xl font-bold" style={{ color: valueColor(m.avg_return) }}>
              {arrow} {m.avg_return >= 0 ? "+" : ""}
              {m.avg_return.toFixed(2)}%
            </div>
            <div className="mt-1 text-[11px] font-semibold" style={{ color: winTone }}>
              Win Rate {m.win_rate.toFixed(0)}%
            </div>
            <div className="mt-0.5 text-[10px]" style={{ color: "var(--text-secondary)" }}>
              {m.years} completed samples{m.sample_tier ? ` · ${m.sample_tier.toLowerCase()}` : ""}
            </div>
          </div>
        );
      })}
    </div>
  );
}
