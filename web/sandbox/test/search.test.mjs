// What the search box shows of a found place, and where choosing it goes (src/suggestion.ts).
import assert from "node:assert/strict";
import { test } from "node:test";

import { suggestion } from "../src/suggestion.ts";

const kyoto = {
  place: {
    id: "geonames:1857910", name: "京都市", name_en: "Kyoto", kind: "locality", codes: { iso2: "JP" },
    point: { lat: 35.02, lon: 135.75 }, bbox: { south: 34.88, west: 135.59, north: 35.16, east: 135.92 },
  },
};

test("a suggestion names the place, its English name, kind and country", () => {
  const s = suggestion(kyoto);
  assert.deepEqual([s.id, s.name, s.about], ["geonames:1857910", "京都市", "Kyoto · City or town · Japan"]);
  assert.ok(s.z > 7 && s.z < 11, `zoom ${s.z}`);
});

test("a country is shown whole, and a point without a box close up", () => {
  const japan = { place: { id: "iso:JP", name: "Japan", kind: "country", codes: { iso2: "JP" }, point: { lat: 36, lon: 138 }, bbox: { south: 24, west: 123, north: 45.5, east: 146 } } };
  assert.equal(suggestion(japan).about, "Country");
  assert.ok(suggestion(japan).z < 5);
  assert.equal(suggestion({ place: { id: "x", name: "X", kind: "airport", point: { lat: 0, lon: 0 } } }).z, 12);
  assert.equal(suggestion({ place: { id: "x", name: "X", kind: "airport" } }), null);
});
