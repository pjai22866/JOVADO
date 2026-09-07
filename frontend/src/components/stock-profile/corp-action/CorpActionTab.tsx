"use client";

import { GlassCard } from "@/components/ui/GlassCard";
import { AnnouncementsFeed } from "./AnnouncementsFeed";
import { DividendsSplitsCard } from "./DividendsSplitsCard";
import { IndustryNewsFeed } from "./IndustryNewsFeed";
import { PeersCard } from "./PeersCard";

function SectionCard({ title, caption, children }: { title: string; caption?: string; children: React.ReactNode }) {
  return (
    <GlassCard>
      <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        {title}
      </h3>
      {caption && (
        <p className="-mt-0.5 mb-3 text-xs" style={{ color: "var(--text-secondary)" }}>
          {caption}
        </p>
      )}
      <div className={caption ? "" : "mt-4"}>{children}</div>
    </GlassCard>
  );
}

export function CorpActionTab({ symbol }: { symbol: string }) {
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <SectionCard title="Dividends & Splits" caption="Last 5 years, most recent first">
          <DividendsSplitsCard symbol={symbol} />
        </SectionCard>

        <SectionCard title="Peers">
          <PeersCard symbol={symbol} />
        </SectionCard>
      </div>

      <SectionCard
        title="Corporate Announcements"
        caption="NSE official filings + media coverage, merged chronologically. 1d/5d = observed price reaction, not sentiment analysis."
      >
        <AnnouncementsFeed symbol={symbol} />
      </SectionCard>

      <SectionCard title="Industry News" caption="Aggregated across this stock's top industry peers">
        <IndustryNewsFeed symbol={symbol} />
      </SectionCard>
    </div>
  );
}
