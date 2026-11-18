"use client";

import Image from "next/image";
import Link from "next/link";
import tradonMark from "@/app/icon.png";
import { usePathname } from "next/navigation";
import { ThemeToggle } from "./ThemeToggle";
import { UpstoxStatusBadge } from "./UpstoxStatusBadge";

const TABS = [
  { label: "Research", href: "/research/stock-profile", active: true },
  { label: "Seasonality", href: "/research/seasonality", active: true },
  { label: "Heatmaps", href: "/heatmaps", active: true },
  { label: "Scan", href: "/scan", active: true },
  { label: "Indices", href: "/indices", active: true },
  { label: "Trend", href: "/trend-analyzer", active: true },
  { label: "Watchlist", href: "/watchlist", active: true },
  { label: "Portfolio Overview", href: "/portfolio-overview", active: true },
  { label: "Alerts", href: "/alerts", active: true },
  { label: "Data", href: "/data-health", active: true },
  { label: "F&O", href: "/fno", active: true },
] as const;

export function TopNav() {
  const pathname = usePathname();

  return (
    <header
      className="sticky top-0 z-30 flex min-h-16 flex-wrap items-center justify-between gap-2 border-b px-4 py-2 md:flex-nowrap md:px-6"
      style={{ borderColor: "var(--nav-border)", backgroundColor: "var(--nav-bg)", backdropFilter: "blur(16px)" }}
    >
      <div className="flex min-w-0 items-center gap-4 md:gap-5">
        <Link href="/" aria-label="TradON home" className="flex shrink-0 items-center gap-2 rounded-lg text-[1.375rem] font-extrabold tracking-[-0.06em]" style={{ color: "var(--text-primary)" }}>
          <Image src={tradonMark} alt="" width={32} height={32} unoptimized />
          <span aria-hidden="true">Trad<span style={{ color: "var(--accent-up-text)" }}>ON</span></span>
        </Link>
        <nav aria-label="Primary navigation" className="hidden items-center gap-1 xl:flex">
          {TABS.map((tab) => {
            const isCurrent = tab.active && pathname.startsWith(tab.href);
            if (!tab.active) {
              return (
                <span
                  key={tab.label}
                  title="Coming soon"
                  aria-disabled="true"
                  className="cursor-not-allowed rounded-full px-3 py-1.5 text-sm font-medium opacity-40"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {tab.label}
                </span>
              );
            }
            return (
              <Link
                key={tab.label}
                href={tab.href}
                aria-current={isCurrent ? "page" : undefined}
                className="rounded-full px-3 py-1.5 text-sm font-medium transition-colors"
                style={
                  isCurrent
                    ? { backgroundColor: "var(--accent-dim)", color: "var(--accent-up-text)" }
                    : { color: "var(--text-secondary)" }
                }
              >
                {tab.label}
              </Link>
            );
          })}
        </nav>
      </div>
      <div className="flex shrink-0 items-center gap-3">
        <UpstoxStatusBadge />
        <ThemeToggle />
      </div>
      <nav aria-label="Primary navigation on compact screens" className="order-3 flex w-full items-center gap-1 overflow-x-auto xl:hidden">
        {TABS.map((tab) => {
          const isCurrent = tab.active && pathname.startsWith(tab.href);
          if (!tab.active) {
            return (
              <span
                key={tab.label}
                title="Coming soon"
                aria-disabled="true"
                className="shrink-0 cursor-not-allowed rounded-full px-3 py-2 text-sm font-medium opacity-40"
                style={{ color: "var(--text-secondary)" }}
              >
                {tab.label}
              </span>
            );
          }
          return (
            <Link
              key={tab.label}
              href={tab.href}
              aria-current={isCurrent ? "page" : undefined}
              className="shrink-0 rounded-full px-3 py-2 text-sm font-medium"
              style={
                isCurrent
                  ? { backgroundColor: "var(--accent-dim)", color: "var(--accent-up-text)" }
                  : { color: "var(--text-secondary)" }
              }
            >
              {tab.label}
            </Link>
          );
        })}
      </nav>
    </header>
  );
}
