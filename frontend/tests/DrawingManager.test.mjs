import test from "node:test";
import assert from "node:assert/strict";
import { DrawingManager } from "../src/components/charts/drawings/DrawingManager.ts";

test("trendline accepts its second anchor in chart whitespace", () => {
  const listeners = [];
  const chart = {
    subscribeClick: (handler) => listeners.push(handler),
    unsubscribeClick: () => undefined,
    applyOptions: () => undefined,
    timeScale: () => ({ coordinateToTime: (x) => 1_700_000_000 + x }),
  };
  let attached = 0;
  let updates = 0;
  const series = {
    coordinateToPrice: (y) => y,
    attachPrimitive: (primitive) => {
      attached += 1;
      primitive.attached({ chart, series, requestUpdate: () => { updates += 1; } });
    },
    detachPrimitive: () => undefined,
  };
  const container = {
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    getBoundingClientRect: () => ({ left: 0, top: 0 }),
  };
  const previousWindow = globalThis.window;
  globalThis.window = { addEventListener: () => undefined, removeEventListener: () => undefined };

  let createdPoints = [];
  const manager = new DrawingManager(
    chart,
    series,
    container,
    {
      onCreate: (_id, _tool, points) => { createdPoints = points; },
      onMove: () => undefined,
      onDelete: () => undefined,
    },
    (id, _tool, points) => ({
      id,
      points,
      selected: false,
      attached: () => undefined,
      triggerUpdate: () => { updates += 1; },
      getHandleAt: () => null,
      dragTo: (start) => start,
    }),
  );

  manager.setActiveTool("trendline");
  listeners[0]({ point: { x: 10, y: 100 }, time: 1_700_000_010 });
  listeners[0]({ point: { x: 30, y: 110 } });

  assert.equal(attached, 1);
  assert.equal(createdPoints.length, 2);
  assert.equal(createdPoints[1].time, 1_700_000_030);
  assert.ok(updates > 0);
  manager.destroy();
  globalThis.window = previousWindow;
});
