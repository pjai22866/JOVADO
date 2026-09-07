import { ReactNode } from "react";

// Chart takes ~65% width, the Technical/Trade-Setup toggle card the
// remaining ~35% — replaces the earlier equal 3-column grid (chart /
// technical / trade setup each their own column).
export function ChartRow({ chart, sidebar }: { chart: ReactNode; sidebar: ReactNode }) {
  return (
    <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[65%_1fr]">
      <div>{chart}</div>
      <div>{sidebar}</div>
    </div>
  );
}
