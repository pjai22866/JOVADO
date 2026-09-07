import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  PrimitiveHoveredItem,
  SeriesAttachedParameter,
  Time,
} from "lightweight-charts";
import type { CanvasRenderingTarget2D } from "fancy-canvas";
import type { DrawingPoint, DrawingToolType } from "@/types/chart-drawings";

export interface PxPoint {
  x: number;
  y: number;
}

// What a mousedown grabbed: a specific anchor (its index into `points`)
// to drag independently, or "body" to translate every point by the
// same pixel delta. Horizontal Line (1 point) never distinguishes the
// two; Trendline/Rectangle/Fib Retracement (2+ points) need both.
export type DragHandle = "body" | number;

// Shared coordinate-conversion + lightweight-charts primitive lifecycle
// plumbing for every drawing tool -- built on the library's own native
// Plugins/Primitives API (attachPrimitive/ISeriesPrimitive), not a
// third-party drawing package. Subclasses only implement geometry
// (render, local hit-test, drag semantics); attach/detach/paneViews/
// hitTest wiring lives here once so it isn't duplicated per tool.
export abstract class DrawingPrimitive implements ISeriesPrimitive<Time> {
  id: string;
  toolType: DrawingToolType;
  points: DrawingPoint[];
  selected = false;

  protected chart: SeriesAttachedParameter<Time>["chart"] | null = null;
  protected series: SeriesAttachedParameter<Time>["series"] | null = null;
  protected requestUpdate: (() => void) | null = null;

  constructor(id: string, toolType: DrawingToolType, points: DrawingPoint[]) {
    this.id = id;
    this.toolType = toolType;
    this.points = points;
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.chart = param.chart;
    this.series = param.series;
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.chart = null;
    this.series = null;
    this.requestUpdate = null;
  }

  updateAllViews(): void {}

  // Public wrapper around the protected requestUpdate captured at
  // attach time -- lets DrawingManager (outside this class hierarchy)
  // force a repaint after mutating points in place, without needing
  // bracket-notation access to a protected field.
  triggerUpdate(): void {
    this.requestUpdate?.();
  }

  // time/price -> media-space pixel. null if not currently convertible
  // (e.g. off the loaded data range) -- callers must skip drawing/hit
  // testing for a null result rather than falling back to (0,0).
  protected toPixel(point: DrawingPoint): PxPoint | null {
    if (!this.chart || !this.series) return null;
    const x = this.chart.timeScale().timeToCoordinate(point.time);
    const y = this.series.priceToCoordinate(point.price);
    if (x === null || y === null) return null;
    return { x, y };
  }

  protected toPrice(px: PxPoint): DrawingPoint | null {
    if (!this.chart || !this.series) return null;
    const time = this.chart.timeScale().coordinateToTime(px.x);
    const price = this.series.coordinateToPrice(px.y);
    if (time === null || price === null) return null;
    return { time, price };
  }

  // Shared by every multi-anchor tool (Trendline, Rectangle, Fib
  // Retracement): "body" translates every point by the same pixel
  // delta, a numeric handle moves only that one point. Recomputed from
  // the drag-start snapshot each call, not accumulated -- see dragTo's
  // own doc comment below for why. Horizontal Line doesn't use this
  // (its single point only ever moves in price, never time).
  protected dragPointsGeneric(startPoints: DrawingPoint[], handle: DragHandle, dxPx: number, dyPx: number): DrawingPoint[] {
    if (handle === "body") {
      const moved: DrawingPoint[] = [];
      for (const sp of startPoints) {
        const startPx = this.toPixel(sp);
        if (!startPx) return startPoints;
        const next = this.toPrice({ x: startPx.x + dxPx, y: startPx.y + dyPx });
        if (!next) return startPoints;
        moved.push(next);
      }
      return moved;
    }

    const index = handle;
    const startPx = this.toPixel(startPoints[index]);
    if (!startPx) return startPoints;
    const moved = this.toPrice({ x: startPx.x + dxPx, y: startPx.y + dyPx });
    if (!moved) return startPoints;
    const result = startPoints.map((p) => ({ ...p }));
    result[index] = moved;
    return result;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [
      {
        renderer: (): IPrimitivePaneRenderer => ({
          draw: (target: CanvasRenderingTarget2D) => {
            target.useMediaCoordinateSpace(({ context, mediaSize }) => {
              this.render(context, mediaSize);
            });
          },
        }),
      },
    ];
  }

  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    if (this.getHandleAt(x, y) === null) return null;
    return { cursorStyle: "move", externalId: this.id, zOrder: "normal" };
  }

  // Used by DrawingManager both for selection (hitTest above) and, at
  // mousedown, to decide what a drag should move -- a specific anchor
  // or the whole shape. Returns null when the point isn't on/near the
  // shape at all.
  abstract getHandleAt(x: number, y: number): DragHandle | null;
  abstract render(ctx: CanvasRenderingContext2D, mediaSize: { width: number; height: number }): void;
  // Given the points captured at drag-start, which handle was grabbed,
  // and the pixel delta since then, produce the new points. Recomputed
  // from the drag-start snapshot each call (not accumulated frame-over-
  // frame) so many mousemove events never drift from floating-point
  // error.
  abstract dragTo(startPoints: DrawingPoint[], handle: DragHandle, dxPx: number, dyPx: number): DrawingPoint[];
}
