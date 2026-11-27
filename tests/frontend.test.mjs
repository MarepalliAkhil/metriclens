// Frontend unit tests: node --test tests/frontend.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { esc, fmtValue, compact, fmtPct, can, tipHtml, titleCase, statusBadge } from "../frontend/js/ui.js";
import { niceScale, lineChart, donut, barChart, stackedRows, hbars } from "../frontend/js/charts.js";

test("esc neutralises HTML", () => assert.equal(esc(`<img onerror="x">&'`), "&lt;img onerror=&quot;x&quot;&gt;&amp;&#39;"));
test("value formatting", () => {
  assert.equal(fmtValue(1547348.55, "currency"), "$1.55M"); assert.equal(fmtValue(0.0712, "percent"), "7.12%");
  assert.equal(fmtValue(null, "number"), "—"); assert.equal(fmtValue(1098, "number"), "1,098");
  assert.equal(fmtValue(1234.5, "currency", true), "$1,234.50"); assert.equal(compact(12500), "12.5K");
});
test("pct + roles + titles", () => {
  assert.equal(fmtPct(7.67), "+7.67%"); assert.equal(fmtPct(-1.2, 1), "-1.2%"); assert.equal(titleCase("needs_review"), "Needs Review");
  const viewer = { permissions: ["read"] }; assert.ok(!can(viewer, "metric_write")); assert.ok(can(viewer, "read")); assert.ok(!can(null, "read"));
});
test("tooltip attribute cannot inject markup", () => {
  const t = tipHtml(`<script>alert(1)</script>`, `"><b>x`);
  assert.ok(!t.includes("<") && !t.includes('"'));
});
test("status badge", () => { assert.match(statusBadge("inconsistent"), /b-bad/); assert.match(statusBadge("consistent"), /b-good/); assert.match(statusBadge("needs_review"), /b-warn/); });
test("niceScale", () => { const s = niceScale(1547348, 4); assert.ok(s.max >= 1547348 && s.max / s.step === s.ticks); assert.equal(niceScale(0).max, 1); });
test("charts render data and handle empty", () => {
  const pts = [{ label: "2026-01", value: 5 }, { label: "2026-02", value: 9 }];
  assert.match(lineChart({ series: [{ name: "A", color: "red", points: pts }] }), /<svg/);
  assert.match(lineChart({ series: [{ name: "A", color: "red", points: [] }] }), /No data/);
  assert.match(donut({ segments: [{ label: "a", value: 3, color: "x" }], big: "3" }), /circle/);
  assert.match(donut({ segments: [], big: "0" }), /svg/);
  assert.match(barChart({ items: [{ label: "A <b>", value: 3 }], ref: { value: 4, label: "ref" } }), /&lt;b&gt;/);
  assert.match(stackedRows([{ label: "d", parts: [{ name: "x", value: 1, color: "c" }] }]), /data-tip/);
  assert.match(hbars([]), /No data/);
});
