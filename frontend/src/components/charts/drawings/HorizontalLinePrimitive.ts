import type { DrawingPoint } from "@/types/chart-drawings";
import { DrawingPrimitive, type DragHandle } from "./DrawingPrimitive";

const HIT_TOLERANCE_PX = 6;

// Simplest of the 4 tools (built first, per the incremental plan): one
// anchor point, rendered as a full-width line at that price. Dragging
// moves price only -- time never changes, a horizontal line has no
// time extent by definition.
export class HorizontalLinePrimitive extends DrawingPrimitive {
  constructor(id: string, points: DrawingPoint[]) {
    super(id, "horizontal_line", points);
  }

  render(ctx: CanvasRenderingContext2D, mediaSize: { width: number; height: number }): void {
    const px = this.toPixel(this.points[0]);
    if (!px) return;
    ctx.save();
    ctx.strokeStyle = this.selected ? "#5CFFDA" : "#34E6B8";
    ctx.lineWidth = this.selected ? 2 : 1.5;
    ctx.beginPath();
    ctx.moveTo(0, px.y);
    ctx.lineTo(mediaSize.width, px.y);
    ctx.stroke();
    ctx.restore();
  }

  getHandleAt(x: number, y: number): DragHandle | null {
    const px = this.toPixel(this.points[0]);
    if (!px) return null;
    return Math.abs(y - px.y) <= HIT_TOLERANCE_PX ? "body" : null;
  }

  dragTo(startPoints: DrawingPoint[], _handle: DragHandle, _dxPx: number, dyPx: number): DrawingPoint[] {
    const startPx = this.toPixel(startPoints[0]);
    if (!startPx) return startPoints;
    const moved = this.toPrice({ x: startPx.x, y: startPx.y + dyPx });
    if (!moved) return startPoints;
    return [{ time: startPoints[0].time, price: moved.price }];
  }
}
