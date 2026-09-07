"use client";

import { useEffect, useRef, useState } from "react";
import type { IChartApi, ISeriesApi, SeriesType } from "lightweight-charts";
import { createChartDrawing, deleteChartDrawing, getChartDrawings, updateChartDrawing } from "@/lib/api";
import type { ChartContext, DrawingPoint, DrawingToolType } from "@/types/chart-drawings";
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
}: {
  chart: IChartApi | null;
  series: ISeriesApi<SeriesType> | null;
  container: HTMLElement | null;
  symbol: string;
  timeframe: string;
  chartContext: ChartContext;
}) {
  const managerRef = useRef<DrawingManager | null>(null);
  const [activeTool, setActiveToolState] = useState<ActiveTool>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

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
          // Fire and forget from the caller's perspective -- the
          // primitive is already rendered locally; a failed save just
          // means it won't survive a reload, no UI rollback needed for
          // a first cut.
          createChartDrawing(id, symbol, timeframe, chartContext, toolType, { points }).catch(() => {});
        },
        onMove: (id, points) => {
          updateChartDrawing(id, { points }).catch(() => {});
        },
        onDelete: (id) => {
          deleteChartDrawing(id).catch(() => {});
        },
        onSelectionChange: setSelectedId,
      },
      createPrimitive
    );
    managerRef.current = manager;

    getChartDrawings(symbol, timeframe, chartContext)
      .then((drawings) => {
        for (const d of drawings) manager.loadShape(d.id, d.tool_type, d.data.points);
      })
      .catch(() => {});

    return () => {
      manager.destroy();
      managerRef.current = null;
    };
  }, [chart, series, container, symbol, timeframe, chartContext]);

  function setActiveTool(tool: ActiveTool) {
    setActiveToolState(tool);
    managerRef.current?.setActiveTool(tool);
  }

  function deleteSelected() {
    managerRef.current?.deleteSelected();
  }

  return { activeTool, setActiveTool, selectedId, deleteSelected };
}
