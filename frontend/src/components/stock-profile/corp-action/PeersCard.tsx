"use client";

import Link from "next/link";
import { displayResearchDate } from "@/lib/research-snapshot";
import { useEffect, useRef, useState } from "react";
import { ApiError, getCorpActionPeers } from "@/lib/api";
import type { PeersResponse } from "@/types/stock-profile";

function ReturnCell({ value }: { value: number | null }) {
  if (value === null) {
    return (
      <td className="border-t px-3 py-2 text-right tabular-nums" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
        —
      </td>
    );
  }
  return (
    <td
      className="border-t px-3 py-2 text-right tabular-nums"
      style={{ borderColor: "var(--border)", color: value >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}
    >
      {value >= 0 ? "+" : ""}
      {value.toFixed(2)}%
    </td>
  );
}

export function PeersCard({ symbol }: { symbol: string }) {
  const [data, setData] = useState<PeersResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getCorpActionPeers(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load peers.");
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
    return <div className="animate-pulse rounded-xl" style={{ height: 220, backgroundColor: "var(--surface)" }} />;
  }
  if (data.peers.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No industry peers found{data.industry ? ` for ${data.industry}` : ""}.
      </p>
    );
  }

  return (
    <div>
      <div className="mb-2 text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {data.industry} · Data through {displayResearchDate(data.data_as_of)}
      </div>
      <div className="overflow-x-auto rounded-xl border" style={{ borderColor: "var(--border)" }}>
        <table className="w-full min-w-[320px] border-collapse text-sm">
          <thead>
            <tr style={{ backgroundColor: "var(--accent-dim)" }}>
              {["Symbol", "Close", "Avg volume · 20 sessions", "1M", "3M", "1Y"].map((h, i) => (
                <th
                  key={h}
                  className={`px-3 py-2 text-[10px] font-medium uppercase tracking-wider ${i === 0 ? "text-left" : "text-right"}`}
                  style={{ color: "var(--text-secondary)" }}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.peers.map((p) => (
              <tr key={p.symbol}>
                <td className="border-t px-3 py-2 font-medium" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                  <Link href={`/research/stock-profile/${encodeURIComponent(p.symbol)}`} className="inline-flex min-h-11 items-center" style={{color:"var(--accent-up-text)"}}>{p.symbol} →</Link>
                </td>
                <td className="border-t px-3 py-2 text-right tabular-nums" style={{borderColor:"var(--border)"}}>{p.close == null ? "—" : `₹${p.close.toLocaleString("en-IN")}`}</td>
                <td className="border-t px-3 py-2 text-right tabular-nums" style={{borderColor:"var(--border)"}}>{p.avg_volume_20d>0 ? p.avg_volume_20d.toLocaleString("en-IN") : "—"}</td>
                <ReturnCell value={p.return_1m} />
                <ReturnCell value={p.return_3m} />
                <ReturnCell value={p.return_1y} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
