"use client";

import type { DrawingToolType } from "@/types/chart-drawings";
import type { ActiveTool } from "./drawings/DrawingManager";

// enabled flips to true as each tool's primitive gets built -- next up
// after Horizontal Line is Trendline, then Rectangle, then Fib
// Retracement (same order as the build brief).
const TOOLS: { type: DrawingToolType; label: string; enabled: boolean }[] = [
  { type: "trendline", label: "Trendline", enabled: true },
  { type: "horizontal_line", label: "H-Line", enabled: true },
  { type: "rectangle", label: "Rectangle", enabled: true },
  { type: "fib_retracement", label: "Fib Retracement", enabled: true },
];

function toggleButtonStyle(active: boolean, disabled = false) {
  return {
    backgroundColor: active ? "var(--accent-dim)" : "transparent",
    color: active ? "var(--accent-up-text)" : "var(--text-secondary)",
    opacity: disabled ? 0.4 : 1,
    cursor: disabled ? "not-allowed" : "pointer",
  };
}

export function DrawingToolbar({
  activeTool,
  onSetActiveTool,
  selectedId,
  onDeleteSelected,
}: {
  activeTool: ActiveTool;
  onSetActiveTool: (tool: ActiveTool) => void;
  selectedId: string | null;
  onDeleteSelected: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1 text-xs">
      {TOOLS.map((tool) => {
        const isActive = activeTool === tool.type;
        return (
          <button
            key={tool.type}
            type="button"
            onClick={() => tool.enabled && onSetActiveTool(isActive ? null : tool.type)}
            disabled={!tool.enabled}
            title={tool.enabled ? undefined : "Coming soon"}
            className="rounded-full px-3 py-1"
            style={toggleButtonStyle(isActive, !tool.enabled)}
          >
            {tool.label}
          </button>
        );
      })}
      <button
        type="button"
        onClick={onDeleteSelected}
        disabled={!selectedId}
        title={selectedId ? "Delete selected drawing" : "Select a drawing to delete"}
        className="rounded-full px-3 py-1"
        style={toggleButtonStyle(false, !selectedId)}
      >
        Delete
      </button>
    </div>
  );
}
