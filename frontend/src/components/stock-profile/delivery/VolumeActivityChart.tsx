"use client";

import { useState } from "react";
import type { VolumeActivityDay } from "@/types/stock-profile";

const CLASS_COLOR: Record<VolumeActivityDay["classification"], string> = {
  spike: "var(--accent-up)",
  dry: "var(--down)",
  normal: "var(--text-secondary)",
};

const CLASS_STRENGTH: Record<VolumeActivityDay["classification"], number> = {
  spike: 85,
  dry: 85,
  normal: 25,
};

export function VolumeActivityChart({ days }: { days: VolumeActivityDay[] }) {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);

  if (days.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough volume history for the last 21 days.
      </p>
    );
  }

  const spikeDays = days.filter((d) => d.classification === "spike").length;
  const dryDays = days.filter((d) => d.classification === "dry").length;
  const normalDays = days.filter((d) => d.classification === "normal").length;
  const active = days.find((d) => d.date === selectedDate) ?? days[days.length - 1];

  return (
    <div>
      <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
        {spikeDays} spike day{spikeDays !== 1 ? "s" : ""} · {dryDays} dry day{dryDays !== 1 ? "s" : ""} · {normalDays} normal (last{" "}
        {days.length}d)
      </div>

      <div className="mt-2.5 flex gap-1">
        {days.map((d) => {
          const isSelected = d.date === active.date;
          return (
            <button
              key={d.date}
              type="button"
              onClick={() => setSelectedDate(d.date)}
              onMouseEnter={() => setSelectedDate(d.date)}
              className="h-3 flex-1 rounded-sm"
              style={{
                backgroundColor: `color-mix(in srgb, ${CLASS_COLOR[d.classification]} ${CLASS_STRENGTH[d.classification]}%, var(--surface))`,
                outline: isSelected ? "2px solid var(--accent-peak)" : "1px solid transparent",
                outlineOffset: 1,
              }}
              title={`${d.date}: ${d.classification} · ${d.volume.toLocaleString("en-IN")}`}
            />
          );
        })}
      </div>

      <div className="mt-2 flex items-center justify-between rounded-lg p-2.5" style={{ backgroundColor: "var(--accent-dim)" }}>
        <span className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
          {active.date}
        </span>
        <span className="flex items-center gap-2 text-xs">
          <span className="font-medium capitalize" style={{ color: CLASS_COLOR[active.classification] }}>
            {active.classification}
          </span>
          <span className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
            {active.volume.toLocaleString("en-IN")}
          </span>
        </span>
      </div>
    </div>
  );
}
