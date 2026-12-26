// The page's engine over a stand-in worker: one that holds too much is replaced once it is quiet.

import assert from "node:assert/strict";
import { test } from "node:test";

import { HELD_LIMIT, NO_ENGINE, pageEngine } from "../src/engine.ts";

const tick = () => new Promise((resolve) => setImmediate(resolve));
const settle = async () => {
  for (let i = 0; i < 20; i++) await tick();
};

/** Workers that answer at once (unless `hold`), and say they hold `held` bytes. */
function workers(held) {
  const made = [];
  globalThis.Worker = class {
    constructor() {
      Object.assign(this, { calls: [], held: held[made.length] ?? 0, stopped: false, waiting: [] });
      made.push(this);
      setImmediate(() => this.onmessage({ data: { id: 0 } }));
    }
    postMessage({ id, op, args }) {
      this.calls.push([op, args]);
      const answer = () => this.onmessage({ data: { id, result: `${op} by ${made.indexOf(this)}`, ms: 1, held: this.held } });
      if (this.hold === op) this.waiting.push(answer);
      else setImmediate(answer);
    }
    terminate() {
      this.stopped = true;
    }
  };
  return made;
}

test("a quiet worker that holds too much gives way to one with the same packs", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const made = workers([HELD_LIMIT + 1]);
  const engine = pageEngine(null);
  await engine.setPacks(["world"], [], ["names"]);
  assert.equal(await engine.lookup(1, 2), "lookup by 0");
  t.mock.timers.tick(2000);
  await settle();
  assert.equal(made.length, 1); // not quiet for long enough
  t.mock.timers.tick(2000);
  await settle();
  assert.equal(made.length, 2);
  assert.deepEqual(made[1].calls, [["setPacks", [["world"], [], ["names"]]]]);
  assert.ok(made[0].stopped);
  assert.equal(engine.replaced, 1);
  assert.equal(await engine.lookup(1, 2), "lookup by 1");
  t.mock.timers.tick(60_000); // the fresh one is small: it stays
  await settle();
  assert.equal(made.length, 2);
});

test("a small worker stays, and so does one still answering", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const made = workers([HELD_LIMIT + 1]);
  const engine = pageEngine(null);
  await engine.setPacks(["world"], []);
  made[0].hold = "lookup";
  const asked = engine.lookup(1, 2);
  await settle();
  t.mock.timers.tick(10_000);
  await settle();
  assert.equal(made.length, 1);
  made[0].waiting[0]();
  assert.equal(await asked, "lookup by 0");
});

test("packs that change while the fresh worker opens keep the old one", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const made = workers([HELD_LIMIT + 1]);
  const engine = pageEngine(null);
  await engine.setPacks(["world"], []);
  t.mock.timers.tick(4000);
  const changed = engine.setPacks(["world", "usa"], []);
  await changed;
  await settle();
  assert.equal(made.length, 2);
  assert.ok(made[1].stopped && !made[0].stopped);
  assert.equal(await engine.lookup(1, 2), "lookup by 0");
});

test("without a server behind the page, a worker that can't start leaves no engine, and asks no /v1", async () => {
  globalThis.Worker = class {
    constructor() {
      setImmediate(() => this.onmessage({ data: { id: 0, error: "no WebAssembly" } }));
    }
    terminate() {}
  };
  const asked = [];
  const fetched = globalThis.fetch;
  globalThis.fetch = async (url) => (asked.push(String(url)), new Response("{}"));
  const warn = console.warn;
  console.warn = () => {};
  try {
    const engine = pageEngine("wasm-only");
    assert.equal(await engine.started, "none");
    await assert.rejects(engine.lookup(1, 2), { message: NO_ENGINE });
    await assert.rejects(engine.suggest("Kyiv"), { message: NO_ENGINE });
    assert.deepEqual(await engine.tileLayers(), []);
    assert.deepEqual(asked, []);
    // with a server, the same failure falls back to its /v1
    assert.equal(await pageEngine(null).started, "http");
  } finally {
    globalThis.fetch = fetched;
    console.warn = warn;
  }
});
