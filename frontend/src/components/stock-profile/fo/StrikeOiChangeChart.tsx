"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError, getFoStrikeOiChange } from "@/lib/api";
import type { FoStrikeAddition, FoStrikeOiChange } from "@/types/stock-profile";
import { StrikeOiChangeBarChart } from "./StrikeOiChangeBarChart";

function AdditionsTable({ title, rows, color }: { title: string; rows: FoStrikeAddition[]; color: string }) {
  return (
    <div className="rounded-xl border p-3" style={{ borderColor: "var(--border)" }}>
      <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color }}>
        {title}
      </div>
      <div className="mt-2">
        {rows.map((r) => (
          <div key={r.strike} className="flex items-center justify-between border-b py-1 text-xs last:border-b-0" style={{ borderColor: "var(--border)" }}>
            <span style={{ color: "var(--text-primary)" }}>₹{r.strike.toFixed(0)}</span>
            <span className="tabular-nums" style={{ color: "var(--accent-up-text)" }}>
              +{r.chg_oi.toLocaleString("en-IN")}
            </span>
            <span className="tabular-nums" style={{ color: "var(--text-secondary)" }}>
              {r.oi.toLocaleString("en-IN")}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function StrikeOiChangeChart({ symbol }: { symbol: string }) {
  const [data, setData] = useState<FoStrikeOiChange | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getFoStrikeOiChange(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load strike-wise OI change.");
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
    return <div className="animate-pulse rounded-xl" style={{ height: 200, backgroundColor: "var(--surface)" }} />;
  }
  if (!data.available || !data.strikes || data.strikes.length < 3) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough strike-level F&amp;O data yet.
      </p>
    );
  }

  return (
    <div>
      <div className="mb-2 text-xs" style={{ color: "var(--text-secondary)" }}>
        Expiry: <strong style={{ color: "var(--text-primary)" }}>{data.expiry}</strong>
      </div>
      <StrikeOiChangeBarChart strikes={data.strikes} />
      {data.top_ce_additions && data.top_pe_additions && (
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <AdditionsTable title="Top 5 CE OI Additions" rows={data.top_ce_additions} color="var(--down-text)" />
          <AdditionsTable title="Top 5 PE OI Additions" rows={data.top_pe_additions} color="var(--accent-up-text)" />
        </div>
      )}
    </div>
  );
}
