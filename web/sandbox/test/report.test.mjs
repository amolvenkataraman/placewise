// The coverage report's map steps (src/report.ts).
import assert from "node:assert/strict";
import { test } from "node:test";

import { METRICS, sourceDay, steps, underView } from "../src/report.ts";

const country = (depth, postal, city) => ({ name: "X", depth, shares: { postal }, names: { city }, gaps: [], languages: [], extras: [] });
const report = {
  countries: { AA: country(2, 0.5, [10, 0.1, 1]), BB: country(0, undefined, [0, null, null]), CC: country(3, 0.004, undefined) },
  views: { ZZ: { AA: { depth: 1, shares: { postal: 1 } }, CC: null } },
};
const metric = (id) => METRICS.find((m) => m.id === id);

test("depth and quarters fall in the ramp's four steps", () => {
  assert.deepEqual([...steps(report, metric("depth"), "de_facto")], [["AA", 2], ["BB", 0], ["CC", 3]]);
  assert.deepEqual([...steps(report, metric("postal"), "de_facto")], [["AA", 2], ["BB", 0], ["CC", 0]]);
  assert.deepEqual([...steps(report, metric("english"), "de_facto")], [["AA", 3]], "no data is no step");
  assert.equal(metric("postal").of(report.countries.CC).text, "<1%");
});

test("a worldview's own numbers win, and a country it doesn't have has none", () => {
  assert.equal(underView(report, "AA", "ZZ").depth, 1);
  assert.equal(underView(report, "BB", "ZZ").depth, 0);
  assert.equal(underView(report, "CC", "ZZ"), null);
  assert.equal(steps(report, metric("depth"), "ZZ").has("CC"), false);
});

test("levels only a share-alike pack answers don't count until opted in to", () => {
  const ru = { ...country(3, 0.9, undefined), opt_in: ["admin2", "admin3"], shares: { admin1: 1, admin2: 1, postal: 0.9 } };
  const r = { countries: { RU: ru }, views: {} };
  assert.equal(underView(r, "RU", "de_facto").depth, 1);
  assert.deepEqual(underView(r, "RU", "de_facto").shares, { admin1: 1, postal: 0.9 });
  assert.equal(underView(r, "RU", "de_facto", true).depth, 3);
});

test("a source's day says whether it was downloaded or edited, and whether its review is overdue", () => {
  const geonames = { retrieved: "2026-12-16", updates: "daily", review_by: "2027-03-16", packs: ["world"] };
  assert.deepEqual(sourceDay(geonames, "2027-03-16"), { day: "2026-12-16", kind: "retrieved", overdue: false });
  assert.equal(sourceDay(geonames, "2027-03-17").overdue, true);
  const own = { retrieved: null, edited: "2026-12-20", updates: "curated", review_by: "2027-12-20", packs: ["world"] };
  assert.deepEqual(sourceDay(own, "2027-01-01"), { day: "2026-12-20", kind: "edited", overdue: false });
  const older = { retrieved: "2026-12-16", packs: ["world"] }; // a report made before review dates
  assert.deepEqual(sourceDay(older, "2030-01-01"), { day: "2026-12-16", kind: "retrieved", overdue: false });
  assert.deepEqual(sourceDay(undefined, "2027-01-01"), { day: null, kind: null, overdue: false });
});
