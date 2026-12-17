// Area lookup in the wasm engine (docs/area-lookup.md), over the world pack of PLACEWISE_PACKS
// (a schema-2 directory or a .pw file; without it every test skips): a field the engine calls
// uniform is what lookup answers at points inside the area; boxes and polygons; bad areas refused.
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { init, openPacks } from "../dist/index.js";

const PACKS = process.env.PLACEWISE_PACKS;
const skip = PACKS ? false : "PLACEWISE_PACKS is not set";

function worldPack() {
  const name = readdirSync(PACKS)
    .filter((n) => /^world-\d/.test(n))
    .sort()
    .pop();
  assert.ok(name, `no world pack in ${PACKS}`);
  const path = join(PACKS, name);
  if (name.endsWith(".pw")) return { pw: readFileSync(path) };
  const files = {};
  const walk = (dir, rel) => {
    for (const n of readdirSync(dir)) {
      const p = join(dir, n);
      const r = rel ? `${rel}/${n}` : n;
      if (statSync(p).isDirectory()) walk(p, r);
      else files[r] = readFileSync(p);
    }
  };
  walk(path, "");
  return { files };
}

let opened;
async function engine() {
  if (!opened) {
    await init(readFileSync(fileURLToPath(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url))));
    opened = await openPacks([worldPack()]);
  }
  return opened;
}

const id = (p) => p?.id ?? null;

test("a box inside one country answers it; one across a border straddles it", { skip }, async () => {
  const e = await engine();
  const inside = await e.lookupArea([45.0, -76.0, 45.1, -75.9]); // Ontario, near Ottawa
  assert.equal(id(inside.result.country), "iso:CA");
  assert.ok(!inside.straddles.includes("country"));
  assert.equal(inside.at.length, 1);
  const [lat, lon] = inside.at[0];
  assert.ok(lat >= 45 && lat <= 45.1 && lon >= -76 && lon <= -75.9);

  const border = await e.lookupArea([44.9, -75.2, 45.1, -74.9]); // the St Lawrence: Canada | USA
  assert.ok(border.straddles.includes("country"));
  assert.equal(border.result.country, null);
});

test("uniform fields hold at points inside boxes and polygons", { skip }, async () => {
  const e = await engine();
  let seed = 7;
  const random = () => ((seed = (seed * 1103515245 + 12345) % 2 ** 31) / 2 ** 31);
  for (let k = 0; k < 12; k++) {
    const y = -50 + random() * 110;
    const x = -170 + random() * 340;
    const half = [0.05, 0.5, 2][k % 3];
    const polygon = k % 2 === 1;
    const ring = [[x - half, y - half], [x + half, y - half], [x, y + half]];
    const area = polygon ? { type: "Polygon", coordinates: [ring] } : [y - half, x - half, y + half, x + half];
    const answer = await e.lookupArea(area);
    for (let j = 0; j < 100; j++) {
      // a point in the box, or in the triangle
      let py = y - half + random() * 2 * half;
      let px = x - half + random() * 2 * half;
      if (polygon) {
        const t = (py - (y - half)) / (2 * half);
        px = x - half * (1 - t) + random() * 2 * half * (1 - t);
        py = Math.min(py, y + half);
      }
      const r = await e.lookup(py, px);
      for (const f of ["country", "admin1", "admin2"]) {
        if (answer.straddles.includes(f)) continue;
        assert.equal(id(r[f]), id(answer.result[f]), `${f} at ${py}, ${px} in ${JSON.stringify(area)}`);
      }
      if (!answer.straddles.includes("tz")) assert.equal(r.tz, answer.result.tz);
    }
  }
});

test("lookupAreaMany answers each area in order, as lookupArea does", { skip }, async () => {
  const e = await engine();
  const areas = [[45.0, -76.0, 45.1, -75.9], { type: "Polygon", coordinates: [[[2.2, 48.8], [2.4, 48.8], [2.3, 48.9]]] }];
  const many = await e.lookupAreaMany(areas);
  assert.equal(many.length, 2);
  for (let i = 0; i < areas.length; i++) assert.deepEqual(many[i], await e.lookupArea(areas[i]));
  assert.equal(id(many[1].result.country), "iso:FR");
});

test("bad areas are refused", { skip }, async () => {
  const e = await engine();
  for (const area of [
    [1, 0, 0, 1], // south > north
    [0, 0, 91, 1],
    [0, 0, 1],
    { type: "Polygon", coordinates: [[[0, 0], [1, 1], [1, 0], [0, 1]]] }, // crosses itself
    { type: "Point", coordinates: [0, 0] },
  ]) {
    await assert.rejects(() => e.lookupArea(area), undefined, JSON.stringify(area));
  }
});
