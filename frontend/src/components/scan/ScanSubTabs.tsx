"use client";

// Scan Hub redesign (approved 2026-08-27) -- 3 wired tabs, no dimmed
// entries at this level anymore. "Multi-TF scanner" used to be its own
// dimmed sub-tab here; it's folded into Scan Hub's own My Scanners tile
// grid as one more placeholder tile instead (see ScanTileGrid.tsx) --
// Scan Hub is its natural home now that it exists, not a second
// "coming soon" surface at the tab level.
export const SCAN_TAB_LABELS = ["Screener", "Delivery Shortlist", "Scan Hub", "GCD Cycles", "Scanner Workspace", "Pattern Alerts", "Accumulation Signals"] as const;
export type ScanTabLabel = (typeof SCAN_TAB_LABELS)[number];

export function ScanSubTabs({ activeTab, onTabChange }: { activeTab: ScanTabLabel; onTabChange: (tab: ScanTabLabel) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1 border-b" style={{ borderColor: "var(--border)" }}>
      {SCAN_TAB_LABELS.map((label) => {
        const active = label === activeTab;
        return (
          <button
            key={label}
            type="button"
            onClick={() => onTabChange(label)}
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
