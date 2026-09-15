import { ReactNode } from "react";

// Research keeps the chart full width. The review panel sits below it,
// so neither the chart nor the evidence is squeezed into a laptop side
// rail and both remain readable at every breakpoint.
export function ChartRow({ chart, sidebar }: { chart: ReactNode; sidebar: ReactNode }) {
  return (
    <div className="space-y-4">
      <div className="min-w-0">{chart}</div>
      <div className="min-w-0">{sidebar}</div>
    </div>
  );
}
