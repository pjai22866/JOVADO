import type { PxPoint } from "./DrawingPrimitive";

// Shared pixel-space geometry for hit-testing -- distance helpers only,
// no primitive-instance state, so every tool (trendline, rectangle,
// fib retracement) can reuse the same math for "is the cursor near this
// anchor / this edge".
export function distance(a: PxPoint, b: PxPoint): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

export function distanceToSegment(p: PxPoint, a: PxPoint, b: PxPoint): number {
  const abx = b.x - a.x;
  const aby = b.y - a.y;
  const lenSq = abx * abx + aby * aby;
  if (lenSq === 0) return distance(p, a);
  let t = ((p.x - a.x) * abx + (p.y - a.y) * aby) / lenSq;
  t = Math.max(0, Math.min(1, t));
  return distance(p, { x: a.x + t * abx, y: a.y + t * aby });
}
