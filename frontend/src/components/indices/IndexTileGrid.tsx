"use client";

import { useEffect, useMemo, useState } from "react";
import { ApiError, getIndices, type IndexValue } from "@/lib/api";
import { IndexTile } from "./IndexTile";
import { IndexDrilldownPanel } from "./IndexDrilldownPanel";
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

  useEffect(() => {
    getIndices()
      .then((res) => {
        setIndices(res.indices);
        setError(null);
      })
      .catch((e) => {
        setError(e instanceof ApiError ? e.message : "Couldn't load indices.");
        setIndices(null);
      });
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
      <div className="mt-6 space-y-4">
        <div className="animate-pulse rounded-2xl" style={{ height: 120, backgroundColor: "var(--surface)" }} />
        <div className="animate-pulse rounded-2xl" style={{ height: 120, backgroundColor: "var(--surface)" }} />
      </div>
    );
  }

  function toggleTile(idx: IndexValue, cat: string) {
    setPanel((prev) =>
      prev?.indexName === idx.index_name
        ? null
        : { indexName: idx.index_name, category: cat, advancingCount: idx.advancing_count, constituentCount: idx.constituent_count }
    );
  }

  return (
    <div className="mt-6 space-y-6">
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

            {panel && panel.category === cat && (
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

      {hover && <HoverPreview hover={hover} />}
    </div>
  );
}
