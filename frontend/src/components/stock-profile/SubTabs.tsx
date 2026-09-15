"use client";

import { useState } from "react";
import Link from "next/link";

export const TAB_LABELS = ["Overview", "Technical", "Delivery", "Seasonality", "F&O data", "Corp action", "News"] as const;
export type TabLabel = (typeof TAB_LABELS)[number];

const DIMMED: Partial<Record<TabLabel, boolean>> = { News: true };
// Overview, Delivery, Seasonality, F&O data, and Corp action have real
// content; the rest are structurally present (so the row's final shape
// is locked in) but not wired yet.
const WIRED: Partial<Record<TabLabel, boolean>> = {
  Overview: true,
  Delivery: true,
  Seasonality: true,
  "F&O data": true,
  "Corp action": true,
};

export function SubTabs({
  symbol,
  activeTab,
  onTabChange,
}: {
  symbol: string;
  activeTab: TabLabel;
  onTabChange: (tab: TabLabel) => void;
}) {
  const [notice, setNotice] = useState<string | null>(null);

  return (
    <div className="flex flex-wrap items-center gap-1 border-b" style={{ borderColor: "var(--border)" }}>
      {TAB_LABELS.map((label) => {
        const active = label === activeTab;
        const wired = WIRED[label];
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
            onClick={() => (wired ? onTabChange(label) : setNotice(`${label} — coming soon`))}
            className="-mb-px border-b-2 px-4 py-2.5 text-sm font-medium"
            style={{
              borderColor: active ? "var(--accent-up)" : "transparent",
              color: active ? "var(--text-primary)" : "var(--text-secondary)",
              opacity: DIMMED[label] ? 0.55 : 1,
            }}
          >
            {label}
          </button>
        );
      })}
      {notice && (
        <span className="ml-2 text-xs" style={{ color: "var(--text-secondary)" }}>
          {notice}
        </span>
      )}
    </div>
  );
}
