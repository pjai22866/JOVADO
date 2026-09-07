import type { DrawingPoint } from "@/types/chart-drawings";
import { DrawingPrimitive, type DragHandle, type PxPoint } from "./DrawingPrimitive";
import { distance, distanceToSegment } from "./geometry";

const ANCHOR_HIT_RADIUS_PX = 8;
const BODY_HIT_TOLERANCE_PX = 6;
const ANCHOR_HANDLE_RADIUS_PX = 4;

// Second of the 4 tools. Two independent anchors -- grabbing either
// endpoint adjusts that end only, grabbing the segment body translates
// both points together. A straight line between the two anchors, no
// extension beyond them (unlike a Ray/Extended Line, out of scope here).
export class TrendLinePrimitive extends DrawingPrimitive {
  constructor(id: string, points: DrawingPoint[]) {
    super(id, "trendline", points);
  }

  render(ctx: CanvasRenderingContext2D): void {
    const a = this.toPixel(this.points[0]);
    const b = this.toPixel(this.points[1]);
    if (!a || !b) return;

    ctx.save();
    ctx.strokeStyle = this.selected ? "#5CFFDA" : "#34E6B8";
    ctx.lineWidth = this.selected ? 2 : 1.5;
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();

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
    if (distanceToSegment(p, a, b) <= BODY_HIT_TOLERANCE_PX) return "body";
    return null;
  }

  dragTo(startPoints: DrawingPoint[], handle: DragHandle, dxPx: number, dyPx: number): DrawingPoint[] {
    return this.dragPointsGeneric(startPoints, handle, dxPx, dyPx);
  }
}
