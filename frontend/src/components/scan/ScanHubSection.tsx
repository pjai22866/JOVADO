"use client";

import { useState } from "react";
import { ScanTileGrid } from "./ScanTileGrid";
import { AllMatchesView } from "./AllMatchesView";

const VIEW_LABELS = ["All Matches", "By Scanner"] as const;
type ScanHubView = (typeof VIEW_LABELS)[number];

// Scan Hub redesign (2026-09-02, approved mockup): "All Matches" (new,
// unified symbol-first view across all 20 scanners) toggle-switched
// with "By Scanner" (the existing tile grid, unchanged). Only one view
// visible at a time. "All Matches" is the default per the approved
// mockup's own framing.
export function ScanHubSection() {
  const [view, setView] = useState<ScanHubView>("All Matches");

  return (
    <div>
      <div className="mb-4 inline-flex rounded-full border p-0.5" style={{ borderColor: "var(--border)" }}>
        {VIEW_LABELS.map((label) => {
          const active = label === view;
          return (
            <button
              key={label}
              type="button"
              onClick={() => setView(label)}
              className="rounded-full px-4 py-1.5 text-sm font-medium"
              style={{
                backgroundColor: active ? "var(--accent-dim)" : "transparent",
                color: active ? "var(--text-primary)" : "var(--text-secondary)",
              }}
            >
              {label}
            </button>
          );
        })}
      </div>

      {view === "All Matches" && <AllMatchesView />}
      {view === "By Scanner" && <ScanTileGrid />}
    </div>
  );
}
