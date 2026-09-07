import { useCallback, useRef, useState } from "react";
import { getIndexQuicklookChart, getStockQuicklookChart } from "@/lib/api";
import type { QuicklookChartResponse } from "@/types/all-index";

export type QuickLookKind = "index" | "stock";

export interface QuickLookHoverState {
  kind: QuickLookKind;
  name: string;
  x: number;
  y: number;
  bars: QuicklookChartResponse["bars"] | null;
  loading: boolean;
  available: boolean;
}

const HOVER_DEBOUNCE_MS = 300;

function todayKey(): string {
  return new Date().toISOString().slice(0, 10);
}

// Shared by both the tile grid and the constituent table so hovering
// across either surface behaves identically: a hover-intent debounce (a
// fast pass across many rows/tiles fires nothing), an in-memory cache
// keyed by kind:name:day (re-hovering the same target in a session never
// refetches), and an AbortController per hover cancelled the instant the
// pointer leaves — before the debounce timer or the request resolves.
export function useQuickLookHover() {
  const [hover, setHover] = useState<QuickLookHoverState | null>(null);
  const cacheRef = useRef<Map<string, QuicklookChartResponse>>(new Map());
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const tokenRef = useRef(0);

  const clear = useCallback(() => {
    tokenRef.current += 1;
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = null;
    abortRef.current?.abort();
    abortRef.current = null;
    setHover(null);
  }, []);

  const move = useCallback((x: number, y: number) => {
    setHover((h) => (h ? { ...h, x, y } : h));
  }, []);

  const start = useCallback((kind: QuickLookKind, name: string, x: number, y: number) => {
    if (timerRef.current) clearTimeout(timerRef.current);
    abortRef.current?.abort();
    tokenRef.current += 1;
    const myToken = tokenRef.current;

    const cacheKey = `${kind}:${name}:${todayKey()}`;
    const cached = cacheRef.current.get(cacheKey);
    if (cached) {
      setHover({ kind, name, x, y, bars: cached.available ? (cached.bars ?? null) : null, loading: false, available: cached.available });
      return;
    }

    setHover({ kind, name, x, y, bars: null, loading: false, available: true });

    timerRef.current = setTimeout(() => {
      const controller = new AbortController();
      abortRef.current = controller;
      setHover((h) => (h && h.kind === kind && h.name === name ? { ...h, loading: true } : h));

      const fetcher =
        kind === "index"
          ? getIndexQuicklookChart(name, "1d", controller.signal)
          : getStockQuicklookChart(name, "1d", controller.signal);

      fetcher
        .then((res) => {
          cacheRef.current.set(cacheKey, res);
          if (tokenRef.current !== myToken) return;
          setHover((h) =>
            h && h.kind === kind && h.name === name
              ? { ...h, bars: res.available ? (res.bars ?? null) : null, loading: false, available: res.available }
              : h
          );
        })
        .catch(() => {
          if (tokenRef.current !== myToken) return;
          setHover((h) => (h && h.kind === kind && h.name === name ? { ...h, loading: false, available: false } : h));
        });
    }, HOVER_DEBOUNCE_MS);
  }, []);

  return { hover, start, move, clear };
}
