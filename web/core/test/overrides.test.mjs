// Override rules in the wasm engine (docs/wasm.md, "Override rules"), over the world pack of
// PLACEWISE_PACKS (a schema-2 directory or a .pw file; without it every test skips).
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

test("override rules apply to lookups and search", { skip }, async () => {
  await init(readFileSync(fileURLToPath(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url))));
  const square = { type: "Polygon", coordinates: [[[-80, 43], [-79, 43], [-79, 44], [-80, 44], [-80, 43]]] };
  const engine = await openPacks([worldPack()], {
    overrides: {
      rename: [{ id: "iso:CA-ON", name: "Ontario (ON)", aliases: ["Ont."] }],
      label: [{ within: { geojson: "square.geojson" }, fields: { sublocality: "Square" } }],
      add: [{ kind: "landmark", name: "Test Mark", point: { lat: 43.6532, lon: -79.3832 }, id: "test:mark" }],
    },
    geojson: { "square.geojson": square },
  });
  const r = await engine.lookup(43.6532, -79.3832);
  assert.equal(r.admin1.name, "Ontario (ON)");
  assert.equal(r.sources.admin1, "override:app#1");
  assert.equal(r.sublocality.name, "Square");
  assert.ok(r.label.includes("Ontario (ON)"), r.label);
  assert.deepEqual(r.within.map((p) => p.id), ["test:mark"]);
  assert.equal((await engine.find("Test Mark"))[0].place.id, "test:mark");
  assert.equal((await engine.find("Ont."))[0].place.id, "iso:CA-ON");
  const explained = engine.explainOverrides().map((e) => [e.layer, e.type, e.origin]);
  const repo = explained.filter(([layer]) => layer === "repo");
  assert.ok(repo.length > 0 && repo.every(([, type, origin]) => type === "alias" && origin.startsWith("repo:aliases.toml#")));
  assert.deepEqual(explained.slice(repo.length), [["app", "rename", "app#1"], ["app", "label", "app#2"], ["app", "add", "app#3"]]);
  engine.setOverrides([]);
  assert.equal((await engine.lookup(43.6532, -79.3832)).admin1.name, "Ontario");
  assert.deepEqual(engine.explainOverrides().map((e) => e.layer), repo.map(() => "repo"));
  engine.setRepoLayer(false);
  assert.deepEqual(engine.explainOverrides(), []);
});

test("the repo layer applies by default, and can be turned off", { skip }, async () => {
  await init(readFileSync(fileURLToPath(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url))));
  const on = await openPacks([worldPack()]);
  const origins = on.explainOverrides().map((e) => e.origin);
  assert.ok(origins.length > 0 && origins.every((o) => o.startsWith("repo:aliases.toml#")), origins);
  const off = await openPacks([worldPack()], { repoLayer: false });
  assert.deepEqual(off.explainOverrides(), []);
});
