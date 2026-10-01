"use client";

import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getIndexOfficialDeals } from "@/lib/api";
import type { IndexOfficialDealsResponse } from "@/types/all-index";

function formatNumber(value: number | null): string {
  return value === null ? "—" : value.toLocaleString("en-IN", { maximumFractionDigits: 0 });
}

function formatPrice(value: number | null): string {
  return value === null ? "—" : `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

export function OfficialDealWatch({ indexName }: { indexName: string }) {
  const [data, setData] = useState<IndexOfficialDealsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getIndexOfficialDeals(indexName)
      .then((result) => {
        if (!active) return;
        setData(result);
        setError(null);
      })
      .catch((cause) => {
        if (!active) return;
        setError(cause instanceof ApiError ? cause.message : "Couldn't load official NSE deal disclosures.");
      });
    return () => {
      active = false;
    };
  }, [indexName]);

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Official disclosure watch</p>
          <h3 className="mt-1 font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>NSE bulk & block deal watch</h3>
          <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
            Latest official NSE disclosures only, filtered to {indexName} constituents.
          </p>
        </div>
        {data && <Badge tone={data.source_status === "available" ? "neutral" : "warning"}>{data.source_status === "available" ? "Official NSE" : "Source unavailable"}</Badge>}
      </div>

      {error && error !== "Not Found" ? (
        <p className="mt-4 text-sm" style={{ color: "var(--down-text)" }}>{error}</p>
      ) : error === "Not Found" ? (
        <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>
          The official NSE deal service is updating. No deal data has been estimated or substituted.
        </p>
      ) : !data ? (
        <div className="mt-4 h-28 animate-pulse rounded-xl" style={{ backgroundColor: "var(--surface)" }} />
      ) : data.source_status === "unavailable" ? (
        <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>
          NSE&apos;s official large-deal feed is temporarily unavailable. No deal data has been estimated or substituted.
        </p>
      ) : data.deals.length === 0 ? (
        <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>
          No latest official bulk/block deal disclosure matches this sector&apos;s current constituents.
        </p>
      ) : (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead style={{ color: "var(--text-secondary)" }}>
              <tr className="border-b" style={{ borderColor: "var(--border-default)" }}>
                <th className="px-2 py-2 font-medium">Symbol</th>
                <th className="px-2 py-2 font-medium">Type</th>
                <th className="px-2 py-2 font-medium">Side</th>
                <th className="px-2 py-2 text-right font-medium">Quantity</th>
                <th className="px-2 py-2 text-right font-medium">Price</th>
                <th className="px-2 py-2 font-medium">Reported party</th>
              </tr>
            </thead>
            <tbody>
              {data.deals.map((deal, position) => (
                <tr key={`${deal.symbol}-${deal.trade_date ?? "latest"}-${position}`} className="border-b" style={{ borderColor: "var(--border-default)" }}>
                  <td className="px-2 py-3 font-semibold" style={{ color: "var(--text-primary)" }}>{deal.symbol}</td>
                  <td className="px-2 py-3" style={{ color: "var(--text-secondary)" }}>{deal.deal_type}</td>
                  <td className="px-2 py-3"><Badge tone={deal.side === "BUY" ? "up" : deal.side === "SELL" ? "down" : "neutral"}>{deal.side}</Badge></td>
                  <td className="px-2 py-3 text-right tabular-nums" style={{ color: "var(--text-primary)" }}>{formatNumber(deal.quantity)}</td>
                  <td className="px-2 py-3 text-right tabular-nums" style={{ color: "var(--text-primary)" }}>{formatPrice(deal.price)}</td>
                  <td className="max-w-60 truncate px-2 py-3" title={deal.client_name ?? undefined} style={{ color: "var(--text-secondary)" }}>{deal.client_name ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs" style={{ color: "var(--text-secondary)" }}>
        <span>A reported deal is disclosure evidence, not a trade instruction.</span>
        {data && <a href={data.source_url} target="_blank" rel="noreferrer" className="underline" style={{ color: "var(--accent-up-text)" }}>Open official NSE report ↗</a>}
      </div>
    </GlassCard>
  );
}
