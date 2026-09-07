"use client";

import { FormEvent, useEffect, useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { searchSymbols } from "@/lib/api";
import type { SymbolSearchResult } from "@/types/stock-profile";
import styles from "../chart-intelligence.module.css";

const SYMBOL_PATTERN = /^[A-Z0-9&.-]{1,64}$/;

function normalizeSymbol(value: string): string {
  return value.trim().toUpperCase();
}

export function SymbolWorkspaceSearch({ initialSymbol = "" }: { initialSymbol?: string }) {
  const router = useRouter();
  const listId = useId();
  const helpId = useId();
  const statusId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState(initialSymbol);
  const [results, setResults] = useState<SymbolSearchResult[]>([]);
  const [expanded, setExpanded] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [searchState, setSearchState] = useState<"idle" | "loading" | "ready" | "unavailable">("idle");
  const [searchEnabled, setSearchEnabled] = useState(false);

  useEffect(() => {
    const normalized = normalizeSymbol(query);
    if (!searchEnabled || normalized.length < 2) {
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchSymbols(normalized, "stock", controller.signal)
        .then((response) => {
          setResults(response.results);
          setActiveIndex(0);
          setExpanded(true);
          setSearchState("ready");
        })
        .catch((error: unknown) => {
          if (error instanceof DOMException && error.name === "AbortError") return;
          setResults([]);
          setExpanded(true);
          setSearchState("unavailable");
        });
    }, 220);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query, searchEnabled]);

  useEffect(() => {
    function closeOnOutsidePointer(event: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setExpanded(false);
        setSearchEnabled(false);
      }
    }
    document.addEventListener("pointerdown", closeOnOutsidePointer);
    return () => document.removeEventListener("pointerdown", closeOnOutsidePointer);
  }, []);

  function openWorkspace(symbol: string) {
    const normalized = normalizeSymbol(symbol);
    if (!SYMBOL_PATTERN.test(normalized)) return;
    setQuery(normalized);
    setExpanded(false);
    setSearchEnabled(false);
    router.push(`/chart-intelligence?symbol=${encodeURIComponent(normalized)}`);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (expanded && results[activeIndex]) {
      openWorkspace(results[activeIndex].symbol);
      return;
    }
    openWorkspace(query);
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      setExpanded(false);
      return;
    }
    if (!expanded || results.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((current) => Math.min(current + 1, results.length - 1));
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((current) => Math.max(current - 1, 0));
    }
  }

  const normalizedQuery = normalizeSymbol(query);
  const valid = SYMBOL_PATTERN.test(normalizedQuery);
  const activeDescendant = expanded && results[activeIndex] ? `${listId}-${activeIndex}` : undefined;

  return (
    <div ref={rootRef} className={styles.searchRoot}>
      <form className={styles.searchForm} onSubmit={submit} noValidate aria-label="Search NSE stocks">
        <div className={styles.inputGroup}>
          <label className={styles.searchLabel} htmlFor="chart-intelligence-symbol">
            NSE symbol
          </label>
          <input
            id="chart-intelligence-symbol"
            value={query}
            onChange={(event) => {
              const nextQuery = event.target.value;
              setQuery(nextQuery);
              const normalized = normalizeSymbol(nextQuery);
              if (normalized.length < 2) {
                setResults([]);
                setExpanded(false);
                setSearchState("idle");
                setSearchEnabled(false);
              } else {
                setResults([]);
                setActiveIndex(0);
                setExpanded(true);
                setSearchState("loading");
                setSearchEnabled(true);
              }
            }}
            onFocus={() => {
              if (normalizeSymbol(query).length >= 2) {
                setResults([]);
                setActiveIndex(0);
                setSearchState("loading");
                setSearchEnabled(true);
                setExpanded(true);
              }
            }}
            onKeyDown={handleKeyDown}
            role="combobox"
            aria-autocomplete="list"
            aria-controls={listId}
            aria-expanded={expanded}
            aria-activedescendant={activeDescendant}
            aria-describedby={`${helpId} ${statusId}`}
            autoComplete="off"
            spellCheck={false}
            placeholder="RELIANCE"
            className={styles.searchInput}
          />
          <p id={helpId} className={styles.searchHelp}>
            Choose a result to run the full analysis automatically. Press Enter for an exact NSE symbol.
          </p>
        </div>
        <button className={styles.searchSubmit} type="submit" disabled={!valid} aria-label="Analyze exact symbol" title="Analyze exact symbol">
          <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" /><path d="m13 13 4 4" /></svg>
        </button>
      </form>

      <p id={statusId} className={styles.srOnly} role="status" aria-live="polite">
        {searchState === "loading" && "Searching symbols."}
        {searchState === "ready" && `${results.length} symbol suggestions available.`}
        {searchState === "unavailable" && "Symbol catalogue unavailable. You can still enter a valid NSE symbol manually."}
      </p>

      {expanded && (
        <div className={styles.searchPopover}>
          {searchState === "loading" && <p className={styles.searchMessage}>Searching symbol catalogue…</p>}
          {searchState === "unavailable" && (
            <p className={styles.searchMessage} role="alert">
              Catalogue unavailable. Enter an exact NSE symbol and press Enter.
            </p>
          )}
          {searchState === "ready" && results.length === 0 && (
            <p className={styles.searchMessage}>No catalogue match. Check the symbol before continuing.</p>
          )}
          {results.length > 0 && (
            <ul id={listId} role="listbox" aria-label="NSE symbol suggestions" className={styles.resultList}>
              {results.map((result, index) => (
                <li
                  id={`${listId}-${index}`}
                  key={`${result.type}:${result.symbol}`}
                  role="option"
                  aria-selected={activeIndex === index}
                >
                  <button
                    type="button"
                    tabIndex={-1}
                    className={styles.resultButton}
                    data-active={activeIndex === index}
                    onPointerMove={() => setActiveIndex(index)}
                    onClick={() => openWorkspace(result.symbol)}
                  >
                    <span className={styles.resultSymbol}>{result.symbol}</span>
                    <span className={styles.resultName}>{result.name}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
