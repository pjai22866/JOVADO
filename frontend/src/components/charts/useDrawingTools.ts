"use client";

import { useEffect, useRef, useState } from "react";
import type { IChartApi, ISeriesApi, SeriesType } from "lightweight-charts";
import { createChartDrawing, deleteChartDrawing, getChartDrawings, updateChartDrawing } from "@/lib/api";
import type { ChartContext, DrawingPoint, DrawingToolType } from "@/types/chart-drawings";
import {
  normalizeDrawingSymbol,
  normalizeDrawingTimeframe,
  toCanonicalDrawingPoints,
  toChartDrawingPoints,
  type DrawingTimeEncoding,
} from "@/lib/chartDrawings";
import { DrawingManager, type ActiveTool } from "./drawings/DrawingManager";
import type { DrawingPrimitive } from "./drawings/DrawingPrimitive";
import { HorizontalLinePrimitive } from "./drawings/HorizontalLinePrimitive";
import { TrendLinePrimitive } from "./drawings/TrendLinePrimitive";
import { RectanglePrimitive } from "./drawings/RectanglePrimitive";
import { FibRetracementPrimitive } from "./drawings/FibRetracementPrimitive";

// Tool -> primitive class. All 4 tools now present.
function createPrimitive(id: string, toolType: DrawingToolType, points: DrawingPoint[]): DrawingPrimitive {
  switch (toolType) {
    case "horizontal_line":
      return new HorizontalLinePrimitive(id, points);
    case "trendline":
      return new TrendLinePrimitive(id, points);
    case "rectangle":
      return new RectanglePrimitive(id, points);
    case "fib_retracement":
      return new FibRetracementPrimitive(id, points);
  }
}

// Shared across every chart that hosts drawing tools (QuickLookChart,
// PriceChart) -- attaches a DrawingManager to the given chart/series
// once both are ready, loads persisted drawings for symbol+timeframe+
// chartContext, and wires create/move/delete straight through to the
// chart-drawings API. Callers only need to pass their existing
// chartRef/seriesRef/containerRef; nothing here is QuickLookChart- or
// PriceChart-specific.
export function useDrawingTools({
  chart,
  series,
  container,
  symbol,
  timeframe,
  chartContext,
  timeEncoding,
  timestampForBusinessDate,
}: {
  chart: IChartApi | null;
  series: ISeriesApi<SeriesType> | null;
  container: HTMLElement | null;
  symbol: string;
  timeframe: string;
  chartContext: ChartContext;
  timeEncoding: DrawingTimeEncoding;
  timestampForBusinessDate?: (date: string) => number | null;
}) {
  const managerRef = useRef<DrawingManager | null>(null);
  const [activeTool, setActiveToolState] = useState<ActiveTool>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const retryRef = useRef<(() => void) | null>(null);
  const saveRevisionRef = useRef(0);
  const saveQueuesRef = useRef(new Map<string, Promise<unknown>>());
  const [persistenceState, setPersistenceState] = useState<{ status: DrawingPersistence["status"]; message: string }>({
    status: "loading",
    message: "Loading drawings…",
  });
  const canonicalSymbol = normalizeDrawingSymbol(symbol);
  const canonicalTimeframe = normalizeDrawingTimeframe(timeframe);

  function persist(drawingId: string, operation: () => Promise<unknown>, retry: () => void) {
    const revision = ++saveRevisionRef.current;
    retryRef.current = null;
    setPersistenceState({ status: "saving", message: "Saving drawing…" });
    const previous = saveQueuesRef.current.get(drawingId) ?? Promise.resolve();
    const queued = previous.catch(() => undefined).then(operation);
    saveQueuesRef.current.set(drawingId, queued);
    queued
      .then(() => {
        if (saveQueuesRef.current.get(drawingId) === queued) saveQueuesRef.current.delete(drawingId);
        if (saveRevisionRef.current === revision) {
          setPersistenceState({ status: "saved", message: "Drawings saved" });
        }
      })
      .catch(() => {
        if (saveQueuesRef.current.get(drawingId) === queued) saveQueuesRef.current.delete(drawingId);
        if (saveRevisionRef.current === revision) {
          retryRef.current = retry;
          setPersistenceState({ status: "error", message: "Drawing was not saved" });
        }
      });
  }

  useEffect(() => {
    if (!chart || !series || !container) return;

    const manager = new DrawingManager(
      chart,
      series,
      container,
      {
        onCreate: (id, toolType, points) => {
          // The manager deactivates its own placement mode as soon as a
          // shape is created -- mirror that back into React state so the
          // toolbar button stops showing "active" after a one-click
          // placement (it was otherwise still highlighted even though a
          // second click no longer placed anything).
          setActiveToolState(null);
          // Render immediately, then persist with an explicit status.
          // Failures stay visible and expose a Retry action.
          const canonicalPoints = toCanonicalDrawingPoints(points, canonicalTimeframe);
          const retry = () => persist(id,
            () => createChartDrawing(id, canonicalSymbol, canonicalTimeframe, chartContext, toolType, { points: canonicalPoints }),
            retry,
          );
          retry();
        },
        onMove: (id, points) => {
          const canonicalPoints = toCanonicalDrawingPoints(points, canonicalTimeframe);
          const retry = () => persist(id, () => updateChartDrawing(id, { points: canonicalPoints }), retry);
          retry();
        },
        onDelete: (id) => {
          const retry = () => persist(id, () => deleteChartDrawing(id), retry);
          retry();
        },
        onSelectionChange: setSelectedId,
      },
      createPrimitive
    );
    managerRef.current = manager;

    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setPersistenceState({ status: "loading", message: "Loading drawings…" });
    });
    getChartDrawings(canonicalSymbol, canonicalTimeframe, chartContext)
      .then((drawings) => {
        if (cancelled) return;
        for (const d of drawings) {
          manager.loadShape(d.id, d.tool_type, toChartDrawingPoints(d.data.points, timeEncoding, timestampForBusinessDate));
        }
        setPersistenceState({ status: "idle", message: drawings.length ? `${drawings.length} saved drawing${drawings.length === 1 ? "" : "s"}` : "Drawings ready" });
      })
      .catch(() => {
        if (cancelled) return;
        const retry = () => window.location.reload();
        retryRef.current = retry;
        setPersistenceState({ status: "error", message: "Saved drawings could not load" });
      });

    return () => {
      cancelled = true;
      manager.destroy();
      managerRef.current = null;
    };
  }, [chart, series, container, canonicalSymbol, canonicalTimeframe, chartContext, timeEncoding, timestampForBusinessDate]);

  function setActiveTool(tool: ActiveTool) {
    setActiveToolState(tool);
    managerRef.current?.setActiveTool(tool);
  }

  function deleteSelected() {
    managerRef.current?.deleteSelected();
  }

  const persistence: DrawingPersistence = {
    ...persistenceState,
    retry: () => retryRef.current?.(),
  };

  return { activeTool, setActiveTool, selectedId, deleteSelected, persistence };
}

export interface DrawingPersistence {
  status: "loading" | "idle" | "saving" | "saved" | "error";
  message: string;
  retry: () => void;
}
