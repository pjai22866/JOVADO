"use client";

import { useEffect, useState } from "react";
import { ScanTile } from "./ScanTile";
import { InsideBarPanel } from "./InsideBarPanel";
import { DailyBreakoutPanel } from "./DailyBreakoutPanel";
import { TwentyEmaPanel } from "./TwentyEmaPanel";
import { IpoPanel } from "./IpoPanel";
import { ShootDemandPanel } from "./ShootDemandPanel";
import { CupPatternPanel } from "./CupPatternPanel";
import { BigMoversPanel } from "./BigMoversPanel";
import { Consolidation21dPanel } from "./Consolidation21dPanel";
import { VcpWeeklyPanel } from "./VcpWeeklyPanel";
import { VcpDailyPanel } from "./VcpDailyPanel";
import { Ema20ChartinkPanel } from "./Ema20ChartinkPanel";
import { TightClose3wPanel } from "./TightClose3wPanel";
import { PpcPanel } from "./PpcPanel";
import { BullishSwingPanel } from "./BullishSwingPanel";
import { RvbBreakoutPanel } from "./RvbBreakoutPanel";
import { TightBase3wPanel } from "./TightBase3wPanel";
import { SetupPanel } from "./SetupPanel";
import { ShortlistPanel } from "./ShortlistPanel";
import { CssPanel } from "./CssPanel";
import { IndStrongPanel } from "./IndStrongPanel";
import { SrSwavePanel } from "./SrSwavePanel";
import { getInsideBarAlerts, getDailyBreakoutAlerts, getEma20Alerts, getIpoAlerts, getShootDemandAlerts, getCupPatternAlerts, getBigMoversAlerts, getConsolidation21dAlerts, getVcpWeeklyAlerts, getVcpDailyAlerts, getEma20ChartinkAlerts, getTightClose3wAlerts, getPpcAlerts, getBullishSwingAlerts, getRvbBreakoutAlerts, getTightBase3wAlerts, getSetupAlerts, getShortlistAlerts, getCssAlerts, getIndStrongAlerts, getSrSwaveAlerts } from "@/lib/api";

// The 21 TAOS "My Scanners" registry entries (SCANNER_REGISTRY in the
// old dashboard's my_scanners.py), plus "Multi-TF Scanner" folded in as
// a 22nd tile per the approved redesign -- it used to be its own dimmed
// sub-tab in ScanSubTabs.tsx; Scan Hub is its natural home now.
const MY_SCANNERS = [
  "21-Day Consolidation",
  "VCP",
  "VCP (Daily)",
  "RVB Breakout",
  "3-Week Tight Base",
  "Inside Bar",
  "Shoot Demand",
  "Daily Breakout",
  "20 EMA",
  "3-Week Tight Close",
  "Cup Pattern",
  "Setup",
  "Shortlist",
  "CSS",
  "Industry Strong",
  "PPC",
  "Big Movers",
  "S/R Swing Wave",
  "Bullish Swing",
  "IPO",
  "20 EMA (Chartink)",
  "Multi-TF Scanner",
];

// Registry-driven: each real (non-placeholder) tile name maps to its own
// count-fetcher + drilldown panel. "Inside Bar" (2026-08-27) was the
// first port; this array grows by one line per scanner as each is
// ported from TAOS -- same click-to-open pattern IndexTileGrid uses for
// IndexDrilldownPanel. Every name in MY_SCANNERS not listed here still
// renders as "coming soon".
const LIVE_SCANNER_REGISTRY: {
  name: string;
  fetchCount: () => Promise<number>;
  Panel: React.ComponentType;
}[] = [
  { name: "Inside Bar", fetchCount: () => getInsideBarAlerts().then((r) => r.rows.length), Panel: InsideBarPanel },
  { name: "Daily Breakout", fetchCount: () => getDailyBreakoutAlerts().then((r) => r.rows.length), Panel: DailyBreakoutPanel },
  { name: "20 EMA", fetchCount: () => getEma20Alerts().then((r) => r.rows.length), Panel: TwentyEmaPanel },
  { name: "IPO", fetchCount: () => getIpoAlerts().then((r) => r.rows.length), Panel: IpoPanel },
  { name: "Shoot Demand", fetchCount: () => getShootDemandAlerts().then((r) => r.rows.length), Panel: ShootDemandPanel },
  { name: "Cup Pattern", fetchCount: () => getCupPatternAlerts().then((r) => r.rows.length), Panel: CupPatternPanel },
  { name: "Big Movers", fetchCount: () => getBigMoversAlerts().then((r) => r.rows.length), Panel: BigMoversPanel },
  { name: "21-Day Consolidation", fetchCount: () => getConsolidation21dAlerts().then((r) => r.rows.length), Panel: Consolidation21dPanel },
  { name: "VCP", fetchCount: () => getVcpWeeklyAlerts().then((r) => r.rows.length), Panel: VcpWeeklyPanel },
  { name: "VCP (Daily)", fetchCount: () => getVcpDailyAlerts().then((r) => r.rows.length), Panel: VcpDailyPanel },
  { name: "20 EMA (Chartink)", fetchCount: () => getEma20ChartinkAlerts().then((r) => r.rows.length), Panel: Ema20ChartinkPanel },
  { name: "3-Week Tight Close", fetchCount: () => getTightClose3wAlerts().then((r) => r.rows.length), Panel: TightClose3wPanel },
  { name: "PPC", fetchCount: () => getPpcAlerts().then((r) => r.rows.length), Panel: PpcPanel },
  { name: "Bullish Swing", fetchCount: () => getBullishSwingAlerts().then((r) => r.rows.length), Panel: BullishSwingPanel },
  { name: "RVB Breakout", fetchCount: () => getRvbBreakoutAlerts().then((r) => r.rows.length), Panel: RvbBreakoutPanel },
  { name: "3-Week Tight Base", fetchCount: () => getTightBase3wAlerts().then((r) => r.rows.length), Panel: TightBase3wPanel },
  { name: "Setup", fetchCount: () => getSetupAlerts().then((r) => r.rows.length), Panel: SetupPanel },
  { name: "Shortlist", fetchCount: () => getShortlistAlerts().then((r) => r.rows.length), Panel: ShortlistPanel },
  { name: "CSS", fetchCount: () => getCssAlerts().then((r) => r.rows.length), Panel: CssPanel },
  { name: "Industry Strong", fetchCount: () => getIndStrongAlerts().then((r) => r.rows.length), Panel: IndStrongPanel },
  { name: "S/R Swing Wave", fetchCount: () => getSrSwaveAlerts().then((r) => r.rows.length), Panel: SrSwavePanel },
];

export function ScanTileGrid() {
  const [openTile, setOpenTile] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [counts, setCounts] = useState<Record<string, number | null>>({});

  useEffect(() => {
    LIVE_SCANNER_REGISTRY.forEach(({ name, fetchCount }) => {
      fetchCount()
        .then((count) => setCounts((prev) => ({ ...prev, [name]: count })))
        .catch(() => setCounts((prev) => ({ ...prev, [name]: null })));
    });
  }, []);

  function handleClick(name: string) {
    setOpenTile((prev) => (prev === name ? null : name));
    if (!LIVE_SCANNER_REGISTRY.some((s) => s.name === name)) {
      // All other tiles are still placeholders this round -- same
      // "coming soon" text notice ScanSubTabs.tsx used to show for its
      // old dimmed tab, not a real panel.
      setNotice(`${name} — coming soon`);
    } else {
      setNotice(null);
    }
  }

  const openScanner = LIVE_SCANNER_REGISTRY.find((s) => s.name === openTile);

  return (
    <div className="mt-6 space-y-6">
      <div>
        <div className="mb-2 flex items-center gap-2">
          <span className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            My Scanners
          </span>
          {notice && (
            <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
              {notice}
            </span>
          )}
        </div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
          {MY_SCANNERS.map((name) => (
            <ScanTile
              key={name}
              name={name}
              matchCount={counts[name] ?? null}
              active={openTile === name}
              onClick={() => handleClick(name)}
            />
          ))}
        </div>

        {openScanner && <openScanner.Panel />}
      </div>
    </div>
  );
}
