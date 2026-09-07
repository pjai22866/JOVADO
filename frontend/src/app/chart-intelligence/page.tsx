import type { Metadata } from "next";
import { LiveAnalysisDashboard } from "./_components/LiveAnalysisDashboard";
import { SymbolWorkspaceSearch } from "./_components/SymbolWorkspaceSearch";
import styles from "./chart-intelligence.module.css";

export const metadata: Metadata = {
  title: "Chart Intelligence · JOVADO",
  description: "Auditable five-timeframe NSE stock analysis.",
};

function safeSymbol(value: string | string[] | undefined): string | null {
  const candidate = Array.isArray(value) ? value[0] : value;
  if (!candidate) return null;
  const normalized = candidate.trim().toUpperCase();
  return /^[A-Z0-9&.-]{1,64}$/.test(normalized) ? normalized : null;
}

export default async function ChartIntelligencePage({
  searchParams,
}: {
  searchParams: Promise<{ symbol?: string | string[] }>;
}) {
  const symbol = safeSymbol((await searchParams).symbol);

  return (
    <main className={styles.page}>
      <section className={styles.searchPanel} aria-labelledby="workspace-heading">
        <div>
          <p className={styles.sectionKicker}>JOVADO · Chart Intelligence</p>
          <h1 id="workspace-heading" className={styles.searchTitle}>Stock analysis</h1>
        </div>
        <SymbolWorkspaceSearch key={symbol ?? "empty"} initialSymbol={symbol ?? ""} />
      </section>

      <LiveAnalysisDashboard key={symbol ?? "empty"} symbol={symbol} />
    </main>
  );
}
