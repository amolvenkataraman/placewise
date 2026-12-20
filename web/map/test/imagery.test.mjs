// The imagery under the map (src/imagery.ts). Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";

import { IMAGERY, imagerySource, imageryTiles } from "../src/imagery.ts";

test("the free sources need no key; the keyed ones none without one", () => {
  const s2 = imagerySource("s2-2016");
  assert.equal(imageryTiles(s2), s2.tiles);
  assert.equal(imageryTiles(imagerySource("maptiler")), null);
  assert.equal(imageryTiles(imagerySource("esri"), "  "), null);
});

test("a key goes into the URL as one escaped value", () => {
  const url = imageryTiles(imagerySource("maptiler"), " ab&c=d ");
  assert.ok(url.endsWith("?key=ab%26c%3Dd"), url);
  assert.ok(url.includes("{z}/{x}/{y}"));
});

test("every source is https, credited, and bounded where it is regional", () => {
  for (const s of IMAGERY) {
    assert.match(s.tiles, /^https:\/\//, s.id);
    assert.ok(s.attribution.length > 5, s.id);
    if (["usgs", "swisstopo", "ign"].includes(s.id)) assert.equal(s.bounds?.length, 4, s.id);
  }
  assert.equal(new Set(IMAGERY.map((s) => s.id)).size, IMAGERY.length);
});
