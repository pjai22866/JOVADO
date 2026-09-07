"use client";

const ACTIONS = ["Watchlist", "Alert", "Compare", "AI Report"];

// No-op for now — Watchlist/Alerts/Compare/AI Report are all future
// builds with their own backend work; these buttons exist so the hero
// row's layout is final now instead of shifting later.
export function ActionButtons() {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {ACTIONS.map((action) => (
        <button
          key={action}
          type="button"
          className="rounded-full border px-3.5 py-1.5 text-xs font-medium"
          style={{ borderColor: "var(--border)", color: "var(--text-secondary)", backgroundColor: "var(--surface)" }}
        >
          {action}
        </button>
      ))}
    </div>
  );
}
