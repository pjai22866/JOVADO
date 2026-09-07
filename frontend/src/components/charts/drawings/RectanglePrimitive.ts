import type { DrawingPoint } from "@/types/chart-drawings";
import { DrawingPrimitive, type DragHandle, type PxPoint } from "./DrawingPrimitive";
import { distance } from "./geometry";

const ANCHOR_HIT_RADIUS_PX = 8;
const ANCHOR_HANDLE_RADIUS_PX = 4;

// Third of the 4 tools. Two opposite corners (whichever two the user
// clicked -- not necessarily top-left/bottom-right, min/max is taken at
// render/hit-test time so a corner-drag past the other corner just
// flips the rectangle, same as every mainstream charting tool). Only
// the two ORIGINAL corners are draggable anchors (not all four visual
// corners) -- consistent with Trendline's 2-anchor model, since the
// other two corners are derived, not stored.
export class RectanglePrimitive extends DrawingPrimitive {
  constructor(id: string, points: DrawingPoint[]) {
    super(id, "rectangle", points);
  }

  private bounds(a: PxPoint, b: PxPoint) {
    const x0 = Math.min(a.x, b.x);
    const x1 = Math.max(a.x, b.x);
    const y0 = Math.min(a.y, b.y);
    const y1 = Math.max(a.y, b.y);
    return { x0, x1, y0, y1 };
  }

  render(ctx: CanvasRenderingContext2D): void {
    const a = this.toPixel(this.points[0]);
    const b = this.toPixel(this.points[1]);
    if (!a || !b) return;
    const { x0, x1, y0, y1 } = this.bounds(a, b);

    ctx.save();
    ctx.fillStyle = this.selected ? "rgba(92, 255, 218, 0.18)" : "rgba(52, 230, 184, 0.12)";
    ctx.strokeStyle = this.selected ? "#5CFFDA" : "#34E6B8";
    ctx.lineWidth = this.selected ? 2 : 1.5;
    ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
    ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);

    if (this.selected) {
      ctx.fillStyle = "#5CFFDA";
      for (const p of [a, b]) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, ANCHOR_HANDLE_RADIUS_PX, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();
  }

  getHandleAt(x: number, y: number): DragHandle | null {
    const a = this.toPixel(this.points[0]);
    const b = this.toPixel(this.points[1]);
    if (!a || !b) return null;
    const p: PxPoint = { x, y };

    if (distance(p, a) <= ANCHOR_HIT_RADIUS_PX) return 0;
    if (distance(p, b) <= ANCHOR_HIT_RADIUS_PX) return 1;
    const { x0, x1, y0, y1 } = this.bounds(a, b);
    if (x >= x0 && x <= x1 && y >= y0 && y <= y1) return "body";
    return null;
  }

  dragTo(startPoints: DrawingPoint[], handle: DragHandle, dxPx: number, dyPx: number): DrawingPoint[] {
    return this.dragPointsGeneric(startPoints, handle, dxPx, dyPx);
  }
}
