// The tiles the page keeps after the engine made them (src/tilecache.ts). Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";

import { TileCache } from "../src/tilecache.ts";

const tile = (bytes, fill = 1) => new Uint8Array(bytes).fill(fill).buffer;
const url = (z, x = 0, y = 0, layer = "world/countries") => `pw://geo/${layer}/${z}/${x}/${y}`;

test("a tile comes back as it went in, a copy each time", () => {
  const cache = new TileCache({ lowZoom: 6, lowBytes: 100, bytes: 100 });
  cache.put(url(2), 2, tile(10, 7));
  const a = cache.get(url(2));
  const b = cache.get(url(2));
  assert.deepEqual(new Uint8Array(a), new Uint8Array(10).fill(7));
  assert.notEqual(a, b); // MapLibre takes the buffer it is given
  assert.equal(cache.get(url(3)), undefined);
});

test("city tiles never push out the world's: zooming back out finds them", () => {
  const cache = new TileCache({ lowZoom: 6, lowBytes: 100, bytes: 50 });
  for (let x = 0; x < 4; x++) cache.put(url(3, x), 3, tile(20));
  for (let x = 0; x < 40; x++) cache.put(url(12, x), 12, tile(20)); // a city, many times the budget
  for (let x = 0; x < 4; x++) assert.ok(cache.get(url(3, x)), `world tile ${x}`);
  assert.ok(cache.bytes <= 150);
});

test("each tier drops the tile used longest ago", () => {
  const cache = new TileCache({ lowZoom: 6, lowBytes: 100, bytes: 40 });
  cache.put(url(10, 1), 10, tile(20));
  cache.put(url(10, 2), 10, tile(20));
  cache.get(url(10, 1)); // used again: now the newest
  cache.put(url(10, 3), 10, tile(20));
  assert.ok(cache.get(url(10, 1)));
  assert.equal(cache.get(url(10, 2)), undefined);
  assert.ok(cache.get(url(10, 3)));
});

test("a tile larger than its tier is not kept, and nothing else is dropped for it", () => {
  const cache = new TileCache({ lowZoom: 6, lowBytes: 100, bytes: 40 });
  cache.put(url(10, 1), 10, tile(20));
  cache.put(url(10, 2), 10, tile(60));
  assert.equal(cache.get(url(10, 2)), undefined);
  assert.ok(cache.get(url(10, 1)));
});

test("labels are dropped when the packs change, geometry kept", () => {
  const cache = new TileCache({ lowZoom: 6, lowBytes: 100, bytes: 100 });
  const label = "pw://labels/2/1/1?wv=de_facto&lang=fr&layers=world%2Fcountries";
  cache.put(label, 2, tile(10));
  cache.put(url(2), 2, tile(10));
  cache.drop((key) => key.startsWith("pw://labels/"));
  assert.equal(cache.get(label), undefined);
  assert.ok(cache.get(url(2)));
  assert.equal(cache.bytes, 10);
});
