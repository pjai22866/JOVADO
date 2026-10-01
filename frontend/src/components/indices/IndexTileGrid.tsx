"use client";

import { useEffect, useMemo, useState } from "react";
import { ApiError, getIndices, type IndexValue } from "@/lib/api";
import { IndexTile } from "./IndexTile";
import { IndexDrilldownPanel } from "./IndexDrilldownPanel";
import { SectorRotationRadar } from "./SectorRotationRadar";
import { OverallSectorLeaderboard } from "./OverallSectorLeaderboard";
import { MarketReports } from "./MarketReports";
import { SectorStockActionDesk } from "./SectorStockActionDesk";
import { AllIndexGfsRadar } from "./AllIndexGfsRadar";
import { useQuickLookHover } from "./useQuickLookHover";
import { HoverPreview } from "./HoverPreview";

interface DrilldownTarget {
  indexName: string;
  category: string;
  advancingCount: number | null;
  constituentCount: number | null;
}

const CATEGORIES = ["Broad", "Sector", "Thematic", "Strategy", "F&O"] as const;

function sortByChg(a: IndexValue, b: IndexValue): number {
  if (a.chg_pct === null && b.chg_pct === null) return 0;
  if (a.chg_pct === null) return 1;
  if (b.chg_pct === null) return -1;
  return b.chg_pct - a.chg_pct;
}

export function IndexTileGrid() {
  const [indices, setIndices] = useState<IndexValue[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [panel, setPanel] = useState<DrilldownTarget | null>(null);
  const { hover, start, move, clear } = useQuickLookHover();

  function loadIndices() {
    setError(null);
    setIndices(null);
    getIndices()
      .then((res) => {
        setIndices(res.indices);
        setError(null);
      })
      .catch((e) => {
        setError(e instanceof ApiError ? e.message : "Couldn't load indices.");
        setIndices(null);
      });
  }

  useEffect(() => {
    let active = true;
    getIndices()
      .then((res) => {
        if (!active) return;
        setIndices(res.indices);
        setError(null);
      })
      .catch((e) => {
        if (!active) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load indices.");
        setIndices(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const byCategory = useMemo(() => {
    const map = new Map<string, IndexValue[]>();
    if (!indices) return map;
    for (const cat of CATEGORIES) map.set(cat, []);
    for (const idx of indices) {
      const cat = idx.category ?? "Other";
      if (!map.has(cat)) map.set(cat, []);
      map.get(cat)!.push(idx);
    }
    for (const cat of CATEGORIES) {
      if (cat === "F&O") continue; // single synthetic tile, not chg-sorted
      map.get(cat)?.sort(sortByChg);
    }
    return map;
  }, [indices]);

  if (error) {
    return (
      <p className="mt-6 text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }

  if (!indices) {
    return (
      <div className="mt-6 space-y-4" aria-busy="true" aria-live="polite">
        <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>Loading latest index data…</p>
        <div className="animate-pulse rounded-2xl" style={{ height: 120, backgroundColor: "var(--surface)" }} />
        <div className="animate-pulse rounded-2xl" style={{ height: 120, backgroundColor: "var(--surface)" }} />
      </div>
    );
  }

  if (indices.length === 0) {
    return (
      <section
        className="mt-6 rounded-2xl border p-6"
        style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}
        aria-live="polite"
      >
        <p className="font-medium" style={{ color: "var(--text-primary)" }}>Index data is not available yet.</p>
        <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
          JOVADO has not received an index snapshot for this session. You can try the refresh now; the page will stay clear instead of appearing blank.
        </p>
        <button
          type="button"
          onClick={loadIndices}
          className="mt-4 rounded-lg px-4 py-2 text-sm font-semibold"
          style={{ backgroundColor: "var(--accent)", color: "var(--accent-contrast)" }}
        >
          Refresh index data
        </button>
      </section>
    );
  }

  function toggleTile(idx: IndexValue, cat: string) {
    setPanel((prev) =>
      prev?.indexName === idx.index_name
        ? null
        : { indexName: idx.index_name, category: cat, advancingCount: idx.advancing_count, constituentCount: idx.constituent_count }
    );
  }

  function selectSectorFromRadar(indexName: string) {
    const sector = indices?.find((index) => index.index_name === indexName && index.category === "Sector");
    if (sector) toggleTile(sector, "Sector");
  }

  return (
    <div className="mt-6 space-y-6">
      <MarketReports onSelectIndex={selectSectorFromRadar} />
      <SectorStockActionDesk />
      <OverallSectorLeaderboard indices={indices} onSelectIndex={selectSectorFromRadar} />
      <SectorRotationRadar
        selectedIndexName={panel?.category === "Sector" ? panel.indexName : null}
        onSelectIndex={selectSectorFromRadar}
        fallbackIndices={indices}
      />

      {panel?.category === "Sector" && (
        <IndexDrilldownPanel
          key={panel.indexName}
          indexName={panel.indexName}
          advancingCount={panel.advancingCount}
          constituentCount={panel.constituentCount}
          isSector
        />
      )}

      {CATEGORIES.map((cat) => {
        const rows = byCategory.get(cat) ?? [];
        if (rows.length === 0) return null;
        return (
          <div key={cat}>
            <div className="mb-2 text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
              {cat}
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
              {rows.map((idx) =>
                cat === "F&O" ? (
                  <IndexTile
                    key={idx.index_name}
                    name={idx.index_name}
                    value={null}
                    chgPct={null}
                    ok={idx.ok}
                    advancingCount={idx.advancing_count}
                    constituentCount={idx.constituent_count}
                    advancingPct={idx.advancing_pct}
                    heatDots={idx.heat_dots}
                    valueOnlyLabel="182 stocks"
                    active={panel?.indexName === idx.index_name}
                    onClick={() => toggleTile(idx, cat)}
                    onMouseEnter={(e) => start("index", idx.index_name, e.clientX, e.clientY)}
                    onMouseMove={(e) => move(e.clientX, e.clientY)}
                    onMouseLeave={clear}
                  />
                ) : (
                  <IndexTile
                    key={idx.index_name}
                    name={idx.index_name}
                    value={idx.ok ? idx.value : null}
                    chgPct={idx.ok ? idx.chg_pct : null}
                    ok={idx.ok}
                    stale={idx.stale}
                    asOf={idx.as_of}
                    advancingCount={idx.advancing_count}
                    constituentCount={idx.constituent_count}
                    advancingPct={idx.advancing_pct}
                    heatDots={idx.heat_dots}
                    active={panel?.indexName === idx.index_name}
                    onClick={() => toggleTile(idx, cat)}
                    onMouseEnter={(e) => start("index", idx.index_name, e.clientX, e.clientY)}
                    onMouseMove={(e) => move(e.clientX, e.clientY)}
                    onMouseLeave={clear}
                  />
                )
              )}
            </div>

            {panel && panel.category === cat && cat !== "Sector" && (
              <IndexDrilldownPanel
                key={panel.indexName}
                indexName={panel.indexName}
                advancingCount={panel.advancingCount}
                constituentCount={panel.constituentCount}
              />
            )}
          </div>
        );
      })}

      <AllIndexGfsRadar />

      {hover && <HoverPreview hover={hover} />}
    </div>
  );
}
