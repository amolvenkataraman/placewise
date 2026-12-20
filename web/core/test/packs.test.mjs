// `Engine.setPacks`: packs join and leave an open engine, which then answers as one opened over
// the same packs. The packs are the Rust tests' (crates/placewise/tests/data).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { init, openPacks } from "../dist/index.js";

const bytes = (name) => new Uint8Array(readFileSync(new URL(`../../../crates/placewise/tests/data/${name}.pw`, import.meta.url)));
const names = async (engine) => (await engine.packs()).map((p) => p.name);

/** A pack read in ranges, and how many reads it took. */
function ranged(name) {
  const all = bytes(name);
  const source = { pwSize: all.length, reads: 0, readPw: (at, n) => (source.reads++, all.slice(at, at + n)) };
  return source;
}

test("setPacks adds and drops packs, and keeps what the others have read", async () => {
  await init(readFileSync(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url)));
  const world = ranged("world");
  const engine = await openPacks([world]);
  const alone = await engine.lookup(0.75, -138.25);
  const reads = world.reads;

  await engine.setPacks(["world", "alpha"], [{ pw: bytes("alpha") }]);
  assert.deepEqual(await names(engine), ["world", "alpha"]);
  assert.equal(world.reads, reads, "the world pack was not read again");
  const both = await openPacks([{ pw: bytes("world") }, { pw: bytes("alpha") }]);
  assert.deepEqual(await engine.lookup(0.75, -138.25), await both.lookup(0.75, -138.25));

  await engine.setPacks(["world"]);
  assert.deepEqual(await names(engine), ["world"]);
  assert.deepEqual(await engine.lookup(0.75, -138.25), alone);

  await assert.rejects(engine.setPacks(["world", "beta"]), /beta/);
  assert.deepEqual(await names(engine), ["world"], "a refused change leaves the engine as it was");
});
