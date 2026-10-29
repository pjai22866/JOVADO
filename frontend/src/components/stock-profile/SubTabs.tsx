"use client";

import Link from "next/link";

export const TAB_LABELS = ["Overview", "Technical", "Delivery", "Seasonality", "GCD", "F&O data", "Financials", "Peers", "News", "Corp action"] as const;
export type TabLabel = (typeof TAB_LABELS)[number];

export function SubTabs({
  symbol,
  activeTab,
  onTabChange,
}: {
  symbol: string;
  activeTab: TabLabel;
  onTabChange: (tab: TabLabel) => void;
}) {

  return (
    <div className="flex flex-wrap items-center gap-1 border-b" style={{ borderColor: "var(--border)" }}>
      {TAB_LABELS.map((label) => {
        const active = label === activeTab;
        if (label === "Technical") {
          return (
            <Link
              key={label}
              href={`/trend-analyzer?symbol=${encodeURIComponent(symbol)}`}
              className="-mb-px border-b-2 border-transparent px-4 py-2.5 text-sm font-medium"
              style={{ color: "var(--text-secondary)" }}
            >
              Technical ↗
            </Link>
          );
        }
        return (
          <button
            key={label}
            type="button"
            onClick={() => onTabChange(label)}
            aria-pressed={active}
            className="-mb-px border-b-2 px-4 py-2.5 text-sm font-medium"
            style={{
              borderColor: active ? "var(--accent-up)" : "transparent",
              color: active ? "var(--text-primary)" : "var(--text-secondary)",
            }}
          >
            {label}
          </button>
        );
      })}

    </div>
  );
}
