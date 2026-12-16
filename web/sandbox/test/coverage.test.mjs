// src/coverage.ts against packbuild/coverage/grade.py: every country of a trimmed 2026.11.1 report,
// and a synthetic report reaching the rules that one doesn't, graded as grade.py grades them
// (coverage-fixture.json, written by scripts/coverage_fixture.py; tests/packbuild/
// test_coverage_sandbox.py re-derives its answers with grade.py). Node loads the TypeScript by
// stripping its types.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { FILLS, HATCH, LABELS, adminDepth, grade, grades, hatch, metricKeys, shares } from "../src/coverage.ts";

const fixture = JSON.parse(readFileSync(new URL("./coverage-fixture.json", import.meta.url), "utf8"));

const answer = (g) => [g.level, g.extras, hatch(g), g.why];

for (const [name, report, expected] of [
  ["the 2026.11.1 report", fixture.report, fixture.expected],
  ["the synthetic report", fixture.synthetic, fixture.synthetic_expected],
]) {
  test(`every country of ${name} is graded as grade.py grades it`, () => {
    const got = Object.fromEntries(Object.entries(grades(report)).map(([code, g]) => [code, answer(g)]));
    assert.deepEqual(got, expected);
  });
}

test("seven levels, each with its label and colour", () => {
  for (let level = 0; level <= 6; level++) {
    assert.ok(LABELS[level]);
    assert.match(FILLS[level], /^#[0-9a-f]{6}$/);
  }
  assert.deepEqual(HATCH, { some: FILLS[5], most: FILLS[6] });
});

test("a country the report lacks has no data", () => {
  assert.equal(grade(fixture.report, "ZZ").level, 0);
});

test("metric keys and shares per worldview", () => {
  const keys = metricKeys(fixture.report);
  assert.equal(keys[0], "admin0:*");
  assert.ok(keys.includes("admin1:local"));
  const s = shares(fixture.report, "de_facto", "admin1:*");
  assert.ok(s.US > 0.99 && !("-" in s));
  assert.deepEqual(shares(fixture.report, "XX", "admin1:*"), {});
});

test("admin depth", () => {
  assert.equal(adminDepth({ "admin1:*": 1, "admin2:*": 0.95, "admin3:*": 0.1 }), 2);
  assert.equal(adminDepth(null), 0);
});
