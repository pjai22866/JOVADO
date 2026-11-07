import test from "node:test";
import assert from "node:assert/strict";
import { simpleFrame, simpleSelectedZones } from "../src/lib/simple-support-resistance.ts";

const support = { zone_id: "support", role: "SUPPORT", lower: "99.25", upper: "100.50" };
const resistance = { zone_id: "resistance", role: "RESISTANCE", lower: "110.25", upper: "111.50" };
const frame = { timeframe: "D", status: "READY", support, resistance };
const report = { snapshot_id: "one", simple_support_resistance: { snapshot_id: "one", timeframes: [frame] } };
test("cards and chart receive the exact server-selected zones without reranking", () => {
  assert.equal(simpleFrame(report, "D").support, support);
  assert.deepEqual(simpleSelectedZones(report, "D"), [support, resistance]);
});
test("stale, missing and mismatched snapshots never fall back to structural zones", () => {
  assert.deepEqual(simpleSelectedZones({ snapshot_id: "two", ...{simple_support_resistance: report.simple_support_resistance} }, "D"), []);
  assert.deepEqual(simpleSelectedZones({}, "D"), []);
  assert.deepEqual(simpleSelectedZones(report, "W"), []);
  assert.deepEqual(simpleSelectedZones({ ...report, simple_support_resistance: { snapshot_id: "one", timeframes: [{...frame, status: "STALE"}] } }, "D"), []);
});
