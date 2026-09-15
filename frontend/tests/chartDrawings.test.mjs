import test from "node:test";
import assert from "node:assert/strict";
import {
  normalizeDrawingSymbol,
  normalizeDrawingTimeframe,
  toCanonicalDrawingPoints,
  toChartDrawingPoints,
} from "../src/lib/chartDrawings.ts";

test("provider symbol and timeframe aliases resolve to one drawing scope", () => {
  assert.equal(normalizeDrawingSymbol("nse:hdfcbank.ns"), "HDFCBANK");
  assert.equal(normalizeDrawingTimeframe("Daily"), "1d");
  assert.equal(normalizeDrawingTimeframe("60m"), "1h");
});

test("daily drawing points round-trip between date and timestamp chart surfaces", () => {
  const canonical = toCanonicalDrawingPoints([{ time: 1_757_917_800, price: 100 }], "1D");
  assert.equal(canonical[0].time, "2025-09-15");
  const chartPoints = toChartDrawingPoints(canonical, "timestamp", (date) => date === "2025-09-15" ? 1_757_917_800 : null);
  assert.equal(chartPoints[0].time, 1_757_917_800);
});
