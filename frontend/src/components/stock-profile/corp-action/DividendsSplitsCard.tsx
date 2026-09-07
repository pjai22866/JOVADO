"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError, getCorpActionDividendsSplits } from "@/lib/api";
import type { DividendsSplits } from "@/types/stock-profile";

export function DividendsSplitsCard({ symbol }: { symbol: string }) {
  const [data, setData] = useState<DividendsSplits | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getCorpActionDividendsSplits(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load dividends & splits.");
        setData(null);
      });
  }, [symbol]);

  if (error) {
    return (
      <p className="text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }
  if (!data) {
    return <div className="animate-pulse rounded-xl" style={{ height: 140, backgroundColor: "var(--surface)" }} />;
  }
  if (data.dividends.length === 0 && data.splits.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No dividends or splits in the last 5 years.
      </p>
    );
  }

  return (
    <div>
      <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        Dividends
      </div>
      {data.dividends.length === 0 ? (
        <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>
          None in the last 5 years.
        </p>
      ) : (
        <table className="mt-2 w-full border-collapse text-sm">
          <tbody>
            {data.dividends.map((d) => (
              <tr key={d.date}>
                <td className="border-t py-1.5" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                  {d.date}
                </td>
                <td className="border-t py-1.5 text-right tabular-nums" style={{ borderColor: "var(--border)", color: "var(--accent-up-text)" }}>
                  ₹{d.amount.toFixed(2)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <div className="mt-5 text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        Stock Splits
      </div>
      {data.splits.length === 0 ? (
        <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>
          None in the last 5 years.
        </p>
      ) : (
        <table className="mt-2 w-full border-collapse text-sm">
          <tbody>
            {data.splits.map((s) => (
              <tr key={s.date}>
                <td className="border-t py-1.5" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                  {s.date}
                </td>
                <td className="border-t py-1.5 text-right tabular-nums" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                  {s.ratio}:1
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
