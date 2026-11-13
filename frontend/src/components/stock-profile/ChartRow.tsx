import { ReactNode } from "react";

// Keep the chart dominant on desktops; stack evidence on smaller screens.
export function ChartRow({ chart, sidebar }: { chart: ReactNode; sidebar: ReactNode }) {
  return (
    <div className="grid items-stretch gap-5 xl:grid-cols-[minmax(0,2.2fr)_minmax(300px,1fr)]">
      <div className="min-w-0 xl:flex xl:flex-col">{chart}</div>
      <div className="min-w-0">{sidebar}</div>
    </div>
  );
}
