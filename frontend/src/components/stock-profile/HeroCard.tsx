import Link from "next/link";
import { GlassCard } from "@/components/ui/GlassCard";
import { Badge } from "@/components/ui/Badge";
import { MarketStatus } from "./MarketStatus";
import { StatStrip } from "./StatStrip";
import { LiveQuoteBadge } from "./LiveQuoteBadge";
import type { FundamentalsInfo, PriceInfo, SectorInfo } from "@/types/stock-profile";

export function HeroCard({
  symbol,
  name,
  price,
  sector,
  fundamentals,
}: {
  symbol: string;
  name: string | null;
  price: PriceInfo;
  sector: SectorInfo;
  fundamentals: FundamentalsInfo;
}) {
  const up = (price.change_pct ?? 0) >= 0;

  return (
    <GlassCard className="relative">
      <div className="flex flex-wrap items-start justify-between gap-6">
        {/* Left: symbol, tags, price */}
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-[family-name:var(--font-heading)] text-3xl font-bold" style={{ color: "var(--text-primary)" }}>
              {name ?? symbol}
            </h1>
            <Badge tone="dim">NSE</Badge>
            <LiveQuoteBadge symbol={symbol} />
            <MarketStatus />
          </div>
          <div className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            {symbol} · {[sector.sector, sector.industry].filter(Boolean).join(" / ") || "Industry unavailable"}
          </div>
          <div className="mt-2 flex items-baseline gap-3">
            <span className="font-[family-name:var(--font-heading)] text-2xl font-semibold" style={{ color: "var(--text-primary)" }}>
              ₹{price.close.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
            </span>
            {price.change_pct !== null && (
              <span className="text-sm font-medium" style={{ color: up ? "var(--accent-up-text)" : "var(--down-text)" }}>
                {up ? "▲" : "▼"} {Math.abs(price.change_pct).toFixed(2)}%
              </span>
            )}
          </div>
          <div className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            as of {price.date}
          </div>
        </div>

        <div className="max-w-72 border-l pl-6" style={{ borderColor: "var(--border)" }}>
          <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            TradON workspace
          </div>
          <div className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Research + Technical
          </div>
          <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            Research facts stay on this page. Confirmed trend, RSI, structure and levels open in the separate Technical Analyzer.
          </p>
          <Link href={`/trend-analyzer?symbol=${encodeURIComponent(symbol)}`} className="mt-2 inline-flex min-h-11 items-center text-xs font-semibold" style={{ color: "var(--accent-up-text)" }}>
            Open Technical Analyzer →
          </Link>
        </div>
      </div>

      <div className="mt-4 border-t pt-3" style={{ borderColor: "var(--border)" }}>
        <StatStrip price={price} sector={sector} fundamentals={fundamentals} />
      </div>
    </GlassCard>
  );
}
