"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { ApiError, getCorpActionAnnouncements } from "@/lib/api";
import type { AnnouncementItem, AnnouncementsFeedResponse } from "@/types/stock-profile";

type SourceFilter = "all" | "NSE" | "MEDIA";

const SOURCE_FILTERS: { value: SourceFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "NSE", label: "NSE Official" },
  { value: "MEDIA", label: "Media" },
];

function ReactionValue({ value }: { value: number | null }) {
  if (value === null) {
    return <span style={{ color: "var(--text-secondary)" }}>pending</span>;
  }
  return (
    <strong className="tabular-nums" style={{ color: value >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
      {value >= 0 ? "+" : ""}
      {value.toFixed(2)}%
    </strong>
  );
}

function FeedRow({ item }: { item: AnnouncementItem }) {
  const isNse = item.source === "NSE";
  return (
    <a
      href={item.link ?? undefined}
      target="_blank"
      rel="noopener noreferrer"
      className="mb-3 block rounded-lg py-2.5 pl-3.5 pr-3 last:mb-0 hover:opacity-80"
      style={{
        borderLeft: `3px solid ${isNse ? "var(--accent-up)" : "var(--text-secondary)"}`,
        backgroundColor: "var(--accent-dim)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
          {isNse ? item.category ?? "Announcement" : item.publisher ?? "Media"} · {item.date}
        </span>
        <Badge tone={isNse ? "up" : "dim"}>{isNse ? "NSE Official" : "Media"}</Badge>
      </div>
      <p className="mt-1.5 text-sm" style={{ color: "var(--text-primary)" }}>
        {isNse ? item.summary : item.headline}
      </p>
      <p className="mt-1.5 text-xs" style={{ color: "var(--text-secondary)" }}>
        1d: <ReactionValue value={item.after_1d_pct} /> · 5d: <ReactionValue value={item.after_5d_pct} />
      </p>
    </a>
  );
}

export function AnnouncementsFeed({ symbol }: { symbol: string }) {
  const [data, setData] = useState<AnnouncementsFeedResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>("all");
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = symbol;
    requestKeyRef.current = key;
    getCorpActionAnnouncements(symbol)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load announcements.");
        setData(null);
      });
  }, [symbol]);

  const filteredItems = useMemo(() => {
    if (!data) return [];
    return sourceFilter === "all" ? data.items : data.items.filter((item) => item.source === sourceFilter);
  }, [data, sourceFilter]);

  if (error) {
    return (
      <p className="text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }
  if (!data) {
    return <div className="animate-pulse rounded-xl" style={{ height: 300, backgroundColor: "var(--surface)" }} />;
  }
  if (!data.available || data.items.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No recent announcements or coverage found.
      </p>
    );
  }

  return (
    <div>
      <div className="mb-3 flex gap-1 text-xs">
        {SOURCE_FILTERS.map((f) => (
          <button
            key={f.value}
            type="button"
            onClick={() => setSourceFilter(f.value)}
            className="rounded-full px-3 py-1"
            style={{
              backgroundColor: sourceFilter === f.value ? "var(--accent-dim)" : "transparent",
              color: sourceFilter === f.value ? "var(--accent-up-text)" : "var(--text-secondary)",
            }}
          >
            {f.label}
          </button>
        ))}
      </div>

      {filteredItems.length === 0 ? (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          No {sourceFilter === "NSE" ? "NSE filings" : "media coverage"} in this window.
        </p>
      ) : (
        filteredItems.map((item) => <FeedRow key={item.link ?? `${item.source}-${item.datetime}`} item={item} />)
      )}
    </div>
  );
}
