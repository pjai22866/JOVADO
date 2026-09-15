import type { IChartApi, ISeriesApi, MouseEventParams, SeriesType, Time } from "lightweight-charts";
import type { DrawingPoint, DrawingToolType } from "@/types/chart-drawings";
import type { DragHandle, DrawingPrimitive } from "./DrawingPrimitive";

// How many anchor clicks each tool needs before a shape is created.
// Extending to a new tool only means adding a case here and to the
// createPrimitive factory passed in from the hook -- this file itself
// never needs to change per tool.
const POINTS_REQUIRED: Record<DrawingToolType, number> = {
  horizontal_line: 1,
  trendline: 2,
  rectangle: 2,
  fib_retracement: 2,
};

export type ActiveTool = DrawingToolType | null;

interface DrawingManagerCallbacks {
  onCreate: (id: string, toolType: DrawingToolType, points: DrawingPoint[]) => void;
  onMove: (id: string, points: DrawingPoint[]) => void;
  onDelete: (id: string) => void;
  onSelectionChange?: (id: string | null) => void;
}

interface DragState {
  primitive: DrawingPrimitive;
  handle: DragHandle;
  startPoints: DrawingPoint[];
  startPx: { x: number; y: number };
}

// Framework-agnostic orchestration shared by every chart that hosts
// drawing tools (QuickLookChart, PriceChart) -- click-to-place, select,
// drag-to-move, keyboard delete. Built on lightweight-charts' own
// subscribeClick + native container mouse events; chart pan/zoom is
// suspended (handleScroll/handleScale) only for the duration of an
// active drag so the two don't fight over the same mouse gesture.
export class DrawingManager {
  private chart: IChartApi;
  private series: ISeriesApi<SeriesType>;
  private container: HTMLElement;
  private callbacks: DrawingManagerCallbacks;
  private createPrimitive: (id: string, toolType: DrawingToolType, points: DrawingPoint[]) => DrawingPrimitive;

  private primitives = new Map<string, DrawingPrimitive>();
  private activeTool: ActiveTool = null;
  private pendingPoints: DrawingPoint[] = [];
  private drag: DragState | null = null;
  private selectedId: string | null = null;

  constructor(
    chart: IChartApi,
    series: ISeriesApi<SeriesType>,
    container: HTMLElement,
    callbacks: DrawingManagerCallbacks,
    createPrimitive: (id: string, toolType: DrawingToolType, points: DrawingPoint[]) => DrawingPrimitive
  ) {
    this.chart = chart;
    this.series = series;
    this.container = container;
    this.callbacks = callbacks;
    this.createPrimitive = createPrimitive;

    this.chart.subscribeClick(this.handleClick);
    this.container.addEventListener("mousedown", this.handleMouseDown);
    window.addEventListener("mousemove", this.handleMouseMove);
    window.addEventListener("mouseup", this.handleMouseUp);
    window.addEventListener("keydown", this.handleKeyDown);
  }

  destroy(): void {
    this.chart.unsubscribeClick(this.handleClick);
    this.container.removeEventListener("mousedown", this.handleMouseDown);
    window.removeEventListener("mousemove", this.handleMouseMove);
    window.removeEventListener("mouseup", this.handleMouseUp);
    window.removeEventListener("keydown", this.handleKeyDown);
    for (const primitive of this.primitives.values()) this.series.detachPrimitive(primitive);
    this.primitives.clear();
  }

  setActiveTool(tool: ActiveTool): void {
    this.activeTool = tool;
    this.pendingPoints = [];
  }

  // Reconstructs a persisted drawing on mount/reload -- no onCreate
  // callback fired, this IS the already-saved state.
  loadShape(id: string, toolType: DrawingToolType, points: DrawingPoint[]): void {
    const primitive = this.createPrimitive(id, toolType, points);
    this.primitives.set(id, primitive);
    this.series.attachPrimitive(primitive);
    // attachPrimitive alone doesn't force an immediate repaint -- the
    // click-to-place path only ever appeared to work without this
    // because a real user click already triggers the chart's own
    // repaint around the same time. Loading on mount/reload happens
    // outside any chart interaction, so without this the shape sits
    // attached-but-unpainted until something else nudges the canvas
    // (confirmed bug: a reloaded horizontal line was correctly
    // persisted and attached but invisible until an unrelated repaint).
    primitive.triggerUpdate();
  }

  private requestUpdate(): void {
    // Any primitive's own requestUpdate (captured at attach time) works
    // -- they all point at the same chart repaint.
    this.primitives.values().next().value?.triggerUpdate();
  }

  private clientToLocal(clientX: number, clientY: number): { x: number; y: number } {
    const rect = this.container.getBoundingClientRect();
    return { x: clientX - rect.left, y: clientY - rect.top };
  }

  private handleClick = (param: MouseEventParams<Time>): void => {
    if (!this.activeTool || param.point === undefined || param.point === null) return;
    const time = param.time ?? this.chart.timeScale().coordinateToTime(param.point.x);
    if (time === undefined || time === null) return;
    const price = this.series.coordinateToPrice(param.point.y);
    if (price === null) return;

    this.pendingPoints.push({ time, price });
    const required = POINTS_REQUIRED[this.activeTool];
    if (this.pendingPoints.length < required) return;

    const id = crypto.randomUUID();
    const toolType = this.activeTool;
    const points = this.pendingPoints;
    this.pendingPoints = [];
    this.activeTool = null;

    const primitive = this.createPrimitive(id, toolType, points);
    this.primitives.set(id, primitive);
    this.series.attachPrimitive(primitive);
    primitive.triggerUpdate();
    this.callbacks.onCreate(id, toolType, points);
  };

  private handleMouseDown = (e: MouseEvent): void => {
    if (this.activeTool) return; // placing, not selecting/dragging
    const { x, y } = this.clientToLocal(e.clientX, e.clientY);

    for (const primitive of this.primitives.values()) {
      const handle = primitive.getHandleAt(x, y);
      if (handle !== null) {
        for (const p of this.primitives.values()) p.selected = p === primitive;
        this.selectedId = primitive.id;
        this.callbacks.onSelectionChange?.(primitive.id);
        this.drag = { primitive, handle, startPoints: primitive.points.map((p) => ({ ...p })), startPx: { x, y } };
        this.chart.applyOptions({ handleScroll: false, handleScale: false });
        this.requestUpdate();
        return;
      }
    }

    // Clicked empty space: clear selection.
    if (this.selectedId !== null) {
      for (const p of this.primitives.values()) p.selected = false;
      this.selectedId = null;
      this.callbacks.onSelectionChange?.(null);
      this.requestUpdate();
    }
  };

  private handleMouseMove = (e: MouseEvent): void => {
    if (!this.drag) return;
    const { x, y } = this.clientToLocal(e.clientX, e.clientY);
    const dx = x - this.drag.startPx.x;
    const dy = y - this.drag.startPx.y;
    this.drag.primitive.points = this.drag.primitive.dragTo(this.drag.startPoints, this.drag.handle, dx, dy);
    this.requestUpdate();
  };

  private handleMouseUp = (): void => {
    if (!this.drag) return;
    const { primitive } = this.drag;
    this.chart.applyOptions({ handleScroll: true, handleScale: true });
    this.drag = null;
    this.callbacks.onMove(primitive.id, primitive.points);
  };

  private handleKeyDown = (e: KeyboardEvent): void => {
    if (e.key !== "Delete" && e.key !== "Backspace") return;
    if (!this.selectedId) return;
    const target = document.activeElement;
    const isEditable =
      target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || (target as HTMLElement | null)?.isContentEditable;
    if (isEditable) return;
    this.deleteSelected();
  };

  // Shared by the keyboard shortcut and a toolbar delete button so
  // there's exactly one removal path (detach + map cleanup + callback),
  // not two copies that could drift.
  deleteSelected(): void {
    const id = this.selectedId;
    if (!id) return;
    const primitive = this.primitives.get(id);
    if (!primitive) return;
    this.series.detachPrimitive(primitive);
    this.primitives.delete(id);
    this.selectedId = null;
    this.callbacks.onSelectionChange?.(null);
    this.callbacks.onDelete(id);
  }
}
