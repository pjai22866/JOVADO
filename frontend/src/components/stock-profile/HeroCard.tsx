import { GlassCard } from "@/components/ui/GlassCard";
import { Badge, toneForSignal } from "@/components/ui/Badge";
import { MarketStatus } from "./MarketStatus";
import { StatStrip } from "./StatStrip";
import type { FundamentalsInfo, PriceInfo, SectorInfo, Verdict } from "@/types/stock-profile";

const SIGNAL_LABEL: Record<string, string> = {
  STRONG_BUY: "Strong Buy",
  BUY: "Buy",
  HOLD: "Hold",
  SELL: "Sell",
  STRONG_SELL: "Strong Sell",
};

export function HeroCard({
  symbol,
  price,
  sector,
  fundamentals,
  verdict,
}: {
  symbol: string;
  price: PriceInfo;
  sector: SectorInfo;
  fundamentals: FundamentalsInfo;
  verdict: Verdict | null;
}) {
  const up = (price.change_pct ?? 0) >= 0;
  const isBullish = verdict?.signal === "STRONG_BUY" || verdict?.signal === "BUY";
  const isBearish = verdict?.signal === "SELL" || verdict?.signal === "STRONG_SELL";
  const glow =
    verdict && (verdict.confidence_band === "VERY_HIGH" || verdict.confidence_band === "HIGH")
      ? isBullish
        ? "teal"
        : isBearish
          ? "red"
          : "none"
      : "none";

  return (
    <GlassCard glow={glow} className="relative">
      <div className="flex flex-wrap items-start justify-between gap-6">
        {/* Left: symbol, tags, price */}
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-[family-name:var(--font-heading)] text-3xl font-bold" style={{ color: "var(--text-primary)" }}>
              {symbol}
            </h1>
            <Badge tone="dim">NSE</Badge>
            <MarketStatus />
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

        {/* Right: Smart Engine score */}
        <div>
          {verdict ? (
            <>
              <div className="flex items-baseline gap-2">
                <span
                  className="font-[family-name:var(--font-heading)] text-2xl font-bold"
                  style={{ color: isBullish ? "var(--accent-peak)" : isBearish ? "var(--down-text)" : "var(--text-primary)" }}
                >
                  {verdict.confidence}%
                </span>
                <Badge tone={toneForSignal(verdict.signal)}>{SIGNAL_LABEL[verdict.signal] ?? verdict.signal}</Badge>
              </div>
              <div className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                {verdict.confidence_band.replace("_", " ")} confidence
              </div>
            </>
          ) : (
            <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
              Verdict unavailable — insufficient price history
            </div>
          )}
        </div>
      </div>

      <div className="mt-4 border-t pt-3" style={{ borderColor: "var(--border)" }}>
        <StatStrip price={price} sector={sector} fundamentals={fundamentals} />
      </div>
    </GlassCard>
  );
}
