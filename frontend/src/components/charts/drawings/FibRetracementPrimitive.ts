import type { DrawingPoint } from "@/types/chart-drawings";
import { DrawingPrimitive, type DragHandle, type PxPoint } from "./DrawingPrimitive";
import { distance } from "./geometry";

const ANCHOR_HIT_RADIUS_PX = 8;
const ANCHOR_HANDLE_RADIUS_PX = 4;

// Standard retracement ratios. 0 and 1 land exactly on the two anchors
// (swing low/high) -- not extra levels, just the natural endpoints of
// the 0%..100% band.
const RATIOS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1] as const;

// Last of the 4 tools. Two anchors (like Trendline/Rectangle), but
// nothing is drawn AT the anchors themselves -- instead, 7 horizontal
// levels are derived between their prices (in spirit like Rectangle's
// derived opposite corners), spanning only the horizontal range between
// the two anchor times, not the full chart width like Horizontal Line.
export class FibRetracementPrimitive extends DrawingPrimitive {
  constructor(id: string, points: DrawingPoint[]) {
    super(id, "fib_retracement", points);
  }

  render(ctx: CanvasRenderingContext2D): void {
    const a = this.toPixel(this.points[0]);
    const b = this.toPixel(this.points[1]);
    if (!a || !b) return;
    const x0 = Math.min(a.x, b.x);
    const x1 = Math.max(a.x, b.x);
    const priceA = this.points[0].price;
    const priceB = this.points[1].price;

    ctx.save();
    ctx.font = "10px sans-serif";
    for (const ratio of RATIOS) {
      const price = priceB + (priceA - priceB) * ratio;
      const level = this.toPixel({ time: this.points[0].time, price });
      if (!level) continue;
      const isEndpoint = ratio === 0 || ratio === 1;
      ctx.strokeStyle = this.selected ? "#5CFFDA" : isEndpoint ? "#34E6B8" : "rgba(52, 230, 184, 0.55)";
      ctx.lineWidth = this.selected ? 1.5 : 1;
      ctx.beginPath();
      ctx.moveTo(x0, level.y);
      ctx.lineTo(x1, level.y);
      ctx.stroke();
      ctx.fillStyle = "#8FE3D0";
      ctx.fillText(`${(ratio * 100).toFixed(1)}%  ${price.toFixed(2)}`, x1 + 4, level.y - 2);
    }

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
    const x0 = Math.min(a.x, b.x);
    const x1 = Math.max(a.x, b.x);
    const y0 = Math.min(a.y, b.y);
    const y1 = Math.max(a.y, b.y);
    if (x >= x0 && x <= x1 && y >= y0 && y <= y1) return "body";
    return null;
  }

  dragTo(startPoints: DrawingPoint[], handle: DragHandle, dxPx: number, dyPx: number): DrawingPoint[] {
    return this.dragPointsGeneric(startPoints, handle, dxPx, dyPx);
  }
}
