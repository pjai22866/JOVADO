import type { MonthProgress } from "@/types/stock-profile";

export function CurrentMonthProgress({ progress, monthName }: { progress: MonthProgress; monthName: string }) {
  if (progress.actual_return_pct === null) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No trading days recorded for {monthName} yet.
      </p>
    );
  }

  const actualColor = progress.actual_return_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)";

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm" style={{ color: "var(--text-secondary)" }}>
          {monthName} progress:{" "}
          <strong style={{ color: actualColor }}>
            {progress.actual_return_pct >= 0 ? "+" : ""}
            {progress.actual_return_pct.toFixed(2)}%
          </strong>
          {progress.expected_return_pct !== null && (
            <>
              {" "}
              vs expected{" "}
              <strong style={{ color: "var(--text-primary)" }}>
                {progress.expected_return_pct >= 0 ? "+" : ""}
                {progress.expected_return_pct.toFixed(1)}%
              </strong>
            </>
          )}
        </span>
        <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
          {progress.days_elapsed} days done · {progress.days_left} days left
        </span>
      </div>

      <div className="mt-2.5 h-2.5 overflow-hidden rounded-full" style={{ backgroundColor: "var(--accent-dim)" }}>
        <div
          className="h-full rounded-full transition-[width]"
          style={{ width: `${progress.progress_pct}%`, backgroundColor: actualColor }}
        />
      </div>

      <div className="mt-1.5 flex justify-between text-[10px]" style={{ color: "var(--text-secondary)" }}>
        <span>{progress.ahead_of_pace === null ? "—" : progress.ahead_of_pace ? "Ahead of seasonal avg" : "Behind seasonal avg"}</span>
        <span>{progress.progress_pct}% of month</span>
      </div>
    </div>
  );
}
