"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { searchSymbols } from "@/lib/api";
import type { SymbolSearchResult } from "@/types/stock-profile";

const DEBOUNCE_MS = 200;

// onSelect lets a caller handle the pick itself (e.g. Trend Analyzer sets
// local state instead of navigating) -- omitted, this keeps its original
// navigate-to-Stock-Profile behavior unchanged for existing callers. Its
// second argument (result type) lets a scope="all" caller like Trend
// Analyzer tell stocks and indices apart; existing callers that never
// pass onSelect never see it.
//
// scope defaults to "stock" -- byte-identical to this component's
// original stock-only search for every existing caller (Stock Profile
// passes no scope at all). Trend Analyzer passes "all" to search both
// (2026-08-22).
export function SymbolSearch({
  onSelect,
  scope = "stock",
  showLabel = false,
}: {
  onSelect?: (symbol: string, type: "stock" | "index") => void;
  scope?: "stock" | "index" | "all";
  showLabel?: boolean;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SymbolSearchResult[]>([]);
  const [open, setOpen] = useState(false);
  const [highlighted, setHighlighted] = useState(0);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!query.trim()) return; // empty-query reset happens synchronously in onChange
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      searchSymbols(query, scope)
        .then((res) => {
          setResults(res.results);
          setOpen(res.results.length > 0);
          setHighlighted(0);
        })
        .catch(() => setResults([]));
    }, DEBOUNCE_MS);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [query, scope]);

  function onChange(e: React.ChangeEvent<HTMLInputElement>) {
    const value = e.target.value;
    setQuery(value);
    if (!value.trim()) {
      setResults([]);
      setOpen(false);
    }
  }

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  // No-onSelect fallback (navigate to Stock Profile) is unchanged and
  // stock-only -- the only caller that ever searches indices (Trend
  // Analyzer) always provides onSelect, so this branch never actually
  // sees an index result in practice; there's no per-index URL route to
  // navigate to here anyway.
  function select(symbol: string, type: "stock" | "index") {
    setQuery("");
    setOpen(false);
    if (onSelect) {
      onSelect(symbol, type);
    } else {
      router.push(`/research/stock-profile/${symbol}`);
    }
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (!open || results.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlighted((h) => Math.min(h + 1, results.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlighted((h) => Math.max(h - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      select(results[highlighted].symbol, results[highlighted].type);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  return (
    <div ref={containerRef} className="relative w-64">
      {showLabel && <label htmlFor="jovado-symbol-search" className="mb-1.5 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Search stock or index</label>}
      <input
        id={showLabel ? "jovado-symbol-search" : undefined}
        value={query}
        onChange={onChange}
        onKeyDown={onKeyDown}
        onFocus={() => results.length > 0 && setOpen(true)}
        placeholder="Search symbol..."
        aria-label="Search for a stock symbol"
        className="w-full rounded-full border px-4 py-2 text-sm outline-none"
        style={{
          borderColor: "var(--border)",
          backgroundColor: "var(--bg)",
          color: "var(--text-primary)",
        }}
      />
      {open && (
        <ul
          className="absolute z-40 mt-1 w-full overflow-hidden rounded-xl border shadow-lg"
          style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
        >
          {results.map((r, i) => (
            <li key={`${r.type}:${r.symbol}`}>
              <button
                onClick={() => select(r.symbol, r.type)}
                onMouseEnter={() => setHighlighted(i)}
                className="flex w-full items-baseline justify-between gap-3 px-4 py-2 text-left text-sm"
                style={{
                  backgroundColor: i === highlighted ? "var(--accent-dim)" : "transparent",
                }}
              >
                <span className="flex items-baseline gap-2">
                  <span className="font-medium" style={{ color: "var(--text-primary)" }}>
                    {r.symbol}
                  </span>
                  {/* Type badge only shown once results can actually mix
                      (scope !== "stock") -- Stock Profile's own stock-only
                      search stays visually identical to before. */}
                  {scope !== "stock" && r.type === "index" && (
                    <span className="rounded px-1.5 py-0.5 text-[9px] uppercase" style={{ backgroundColor: "var(--accent-dim)", color: "var(--accent-up-text)" }}>
                      Index
                    </span>
                  )}
                </span>
                <span className="truncate" style={{ color: "var(--text-secondary)" }}>
                  {r.name}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
