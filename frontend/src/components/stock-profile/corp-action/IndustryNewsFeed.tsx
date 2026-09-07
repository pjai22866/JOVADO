"use client";

import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { ApiError, getCorpActionIndustryNews } from "@/lib/api";
import type { IndustryNewsResponse } from "@/types/stock-profile";

export function IndustryNewsFeed({ symbol }: { symbol: string }) {
  const [data, setData] = useState<IndustryNewsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getCorpActionIndustryNews(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load industry news.");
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
    return <div className="animate-pulse rounded-xl" style={{ height: 260, backgroundColor: "var(--surface)" }} />;
  }
  if (!data.available || data.items.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No recent industry coverage found.
      </p>
    );
  }

  return (
    <div>
      {data.items.map((item) => (
        <a
          key={item.link}
          href={item.link}
          target="_blank"
          rel="noopener noreferrer"
          className="block border-t py-3 first:border-t-0 hover:opacity-80"
          style={{ borderColor: "var(--border)" }}
        >
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="up">{item.about_symbol}</Badge>
            {item.publisher && (
              <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                {item.publisher}
              </span>
            )}
            <span className="ml-auto text-xs" style={{ color: "var(--text-secondary)" }}>
              {item.date}
            </span>
          </div>
          <p className="mt-1.5 text-sm" style={{ color: "var(--text-primary)" }}>
            {item.headline}
          </p>
        </a>
      ))}
    </div>
  );
}
