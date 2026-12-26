// The Worker that serves a public Sandbox's packs out of R2 (src/packs.ts, src/worker.ts), over a
// stand-in bucket, cache and assets. Node strips the types.

import assert from "node:assert/strict";
import { test } from "node:test";

import { byteRange, packKey, published, servePack } from "../src/packs.ts";
import worker from "../src/worker.ts";

const SIZE = 1000;
const BYTES = Uint8Array.from({ length: SIZE }, (_, i) => i % 251);
const SHA = "ab".repeat(32);
const INDEX = {
  packs: [
    { name: "world", version: "2026.12.1", url: "/packs/world/", file: "world-2026.12.1.pw", size: SIZE, sha256: SHA },
    { name: "elsewhere", version: "2026.12.1", url: "https://packs.example.org/packs/elsewhere/", file: "elsewhere-2026.12.1.pw", size: 5 },
  ],
};
const FILES = published(INDEX);
const URL_ = "https://sandbox.example.org/packs/world/world-2026.12.1.pw";

/** An R2 bucket over BYTES under the world pack's key, counting its reads. */
function bucket() {
  const reads = [];
  return {
    reads,
    async get(key, options) {
      reads.push({ key, range: options?.range ?? null });
      if (key !== "packs/world/world-2026.12.1.pw") return null;
      const { offset = 0, length = SIZE - offset } = options?.range ?? {};
      return { body: new Response(BYTES.slice(offset, offset + length)).body };
    },
  };
}

/** The Cache API as Cloudflare's behaves: it refuses a 206, and answers a Range from a stored 200. */
function cache() {
  const stored = new Map();
  return {
    stored,
    async match(request) {
      const hit = stored.get(request.url);
      if (!hit) return undefined;
      const range = request.headers.get("Range");
      if (!range) return new Response(hit.slice());
      const [, a, b] = /bytes=(\d+)-(\d+)/.exec(range);
      return new Response(hit.slice(Number(a), Number(b) + 1), { status: 206 });
    },
    async put(request, response) {
      if (response.status === 206) throw new TypeError("Cannot cache a 206");
      stored.set(request.url, new Uint8Array(await response.arrayBuffer()));
    },
  };
}

function context() {
  const waiting = [];
  return { waiting, waitUntil: (p) => waiting.push(p), settle: () => Promise.all(waiting) };
}

const get = (headers = {}, url = URL_, method = "GET") => new Request(url, { method, headers });
const body = async (response) => new Uint8Array(await response.arrayBuffer());

test("a pack file is a name and a .pw file under /packs/, nothing else", () => {
  assert.equal(packKey("/packs/world/world-2026.12.1.pw"), "packs/world/world-2026.12.1.pw");
  assert.equal(packKey("/packs/world-admin/world-admin-2026.12.1.pw"), "packs/world-admin/world-admin-2026.12.1.pw");
  for (const path of [
    "/packs/index.json",
    "/packs/world/",
    "/packs/world/pack.json",
    "/packs/World/world.pw",
    "/packs/world/../world.pw",
    "/packs/world/sub/world.pw",
    "/packs/world/%2e%2e.pw",
    "/packs/world/..pw",
    "/packs//world.pw",
    "/other/world/world.pw",
  ]) {
    assert.equal(packKey(path), null, path);
  }
});

test("only the packs the index lists under this site's /packs/ are served", () => {
  assert.deepEqual([...FILES.keys()], ["packs/world/world-2026.12.1.pw"]);
  assert.equal(FILES.get("packs/world/world-2026.12.1.pw").sha256, SHA);
  assert.equal(published(null).size, 0);
  assert.equal(published({ packs: [{ name: "x", file: "x.pw" }] }).size, 0); // no size: not servable by range
});

test("Range headers parse as the local server's do", () => {
  assert.equal(byteRange(null, SIZE), null);
  assert.deepEqual(byteRange("bytes=0-9", SIZE), { start: 0, end: 10 });
  assert.deepEqual(byteRange("bytes=990-", SIZE), { start: 990, end: SIZE });
  assert.deepEqual(byteRange("bytes=-10", SIZE), { start: 990, end: SIZE });
  assert.deepEqual(byteRange("bytes=-5000", SIZE), { start: 0, end: SIZE });
  assert.deepEqual(byteRange("bytes=995-2000", SIZE), { start: 995, end: SIZE }); // clamped
  assert.equal(byteRange("bytes=1000-", SIZE), "unsatisfiable");
  assert.equal(byteRange("bytes=-0", SIZE), "unsatisfiable");
  for (const ignored of ["items=0-1", "bytes=0-1,5-6", "bytes=5-1", "bytes=-", "bytes=a-b", "bytes 0-1"]) {
    assert.equal(byteRange(ignored, SIZE), null, ignored);
  }
});

test("a range is a 206 with the pack's headers, read from R2 once, then from the cache", async () => {
  const [r2, c, ctx] = [bucket(), cache(), context()];
  const first = await servePack(get({ Range: "bytes=100-199" }), { PACKS: r2 }, ctx, FILES, c);
  assert.equal(first.status, 206);
  assert.equal(first.headers.get("Content-Range"), "bytes 100-199/1000");
  assert.equal(first.headers.get("Content-Length"), "100");
  assert.equal(first.headers.get("Accept-Ranges"), "bytes");
  assert.equal(first.headers.get("ETag"), `"${SHA}"`);
  assert.equal(first.headers.get("Cache-Control"), "public, max-age=31536000, immutable");
  assert.equal(first.headers.get("Cross-Origin-Resource-Policy"), "same-origin");
  assert.equal(first.headers.get("X-Content-Type-Options"), "nosniff");
  assert.equal(first.headers.get("Access-Control-Allow-Origin"), null); // no other site reads them
  assert.deepEqual(await body(first), BYTES.slice(100, 200));
  await ctx.settle();
  assert.deepEqual(r2.reads, [
    { key: "packs/world/world-2026.12.1.pw", range: { offset: 100, length: 100 } },
    { key: "packs/world/world-2026.12.1.pw", range: null }, // the whole pack, into the cache
  ]);
  // a query can't make a miss
  const second = await servePack(get({ Range: "bytes=500-509" }, `${URL_}?bust=1`), { PACKS: r2 }, ctx, FILES, c);
  assert.equal(second.status, 206);
  assert.deepEqual(await body(second), BYTES.slice(500, 510));
  assert.equal(r2.reads.length, 2);
  assert.deepEqual([...c.stored.keys()], [URL_]);
});

test("without a cache, every range is read from R2", async () => {
  const r2 = bucket();
  const response = await servePack(get({ Range: "bytes=-10" }), { PACKS: r2 }, context(), FILES, undefined);
  assert.equal(response.status, 206);
  assert.equal(response.headers.get("Content-Range"), "bytes 990-999/1000");
  assert.deepEqual(await body(response), BYTES.slice(990));
  assert.equal(r2.reads.length, 1);
});

test("a cache that fails is passed by, never in the way", async () => {
  const broken = { match: async () => { throw new Error("no cache"); }, put: async () => { throw new Error("no cache"); } };
  const ctx = context();
  const response = await servePack(get({ Range: "bytes=0-3" }), { PACKS: bucket() }, ctx, FILES, broken);
  assert.deepEqual(await body(response), BYTES.slice(0, 4));
  await ctx.settle();
});

test("a cache that refuses the pack is not filled again: one whole read, not one per range", async () => {
  const r2 = bucket();
  const refusing = { match: async () => undefined, put: async () => { throw new Error("not on this host"); } };
  for (const range of ["bytes=0-3", "bytes=10-19", "bytes=-5"]) {
    const ctx = context();
    const response = await servePack(get({ Range: range }), { PACKS: r2 }, ctx, FILES, refusing);
    assert.equal(response.status, 206);
    await body(response);
    await ctx.settle();
  }
  assert.equal(r2.reads.filter((r) => r.range === null).length, 1, JSON.stringify(r2.reads));
  assert.equal(r2.reads.length, 4);
});

test("no Range, or a range we ignore, is the whole file; HEAD reads nothing", async () => {
  for (const headers of [{}, { Range: "bytes=0-1,4-5" }, { Range: "bytes=0-999" }, { Range: "bytes=0-1", "If-Range": '"old"' }]) {
    const response = await servePack(get(headers), { PACKS: bucket() }, context(), FILES, undefined);
    assert.equal(response.status, 200, JSON.stringify(headers));
    assert.equal(response.headers.get("Content-Length"), String(SIZE));
    assert.equal(response.headers.get("Content-Range"), null);
    assert.equal((await body(response)).length, SIZE);
  }
  const r2 = bucket();
  const head = await servePack(get({ Range: "bytes=0-9" }, URL_, "HEAD"), { PACKS: r2 }, context(), FILES, cache());
  assert.equal(head.status, 206);
  assert.equal(head.headers.get("Content-Length"), "10");
  assert.equal(r2.reads.length, 0);
});

test("an unsatisfiable range is a 416 that names the size, without reading R2", async () => {
  const r2 = bucket();
  const response = await servePack(get({ Range: "bytes=5000-" }), { PACKS: r2 }, context(), FILES, undefined);
  assert.equal(response.status, 416);
  assert.equal(response.headers.get("Content-Range"), "bytes */1000");
  assert.equal(r2.reads.length, 0);
});

test("only GET and HEAD, and only published files; neither costs an R2 read", async () => {
  const r2 = bucket();
  for (const method of ["POST", "PUT", "DELETE", "OPTIONS", "PATCH"]) {
    const response = await servePack(get({}, URL_, method), { PACKS: r2 }, context(), FILES, undefined);
    assert.equal(response.status, 405, method);
    assert.equal(response.headers.get("Allow"), "GET, HEAD");
  }
  for (const url of [
    "https://sandbox.example.org/packs/world/world-2026.11.pw",
    "https://sandbox.example.org/packs/elsewhere/elsewhere-2026.12.1.pw",
    "https://sandbox.example.org/packs/world/secret.txt",
  ]) {
    assert.equal((await servePack(get({}, url), { PACKS: r2 }, context(), FILES, undefined)).status, 404, url);
  }
  assert.equal(r2.reads.length, 0);
});

test("over the rate limit is a 429, counted by the visitor's address", async () => {
  const keys = [];
  const LIMITER = { limit: async ({ key }) => (keys.push(key), { success: keys.length < 2 }) };
  const env = { PACKS: bucket(), LIMITER };
  const headers = { Range: "bytes=0-1", "CF-Connecting-IP": "192.0.2.1" };
  assert.equal((await servePack(get(headers), env, context(), FILES, undefined)).status, 206);
  const refused = await servePack(get(headers), env, context(), FILES, undefined);
  assert.equal(refused.status, 429);
  assert.equal(refused.headers.get("Retry-After"), "10");
  assert.deepEqual(keys, ["192.0.2.1", "192.0.2.1"]);
});

test("the Worker sends everything but pack files to the static assets, and reads the index from them", async () => {
  const asked = [];
  const ASSETS = {
    async fetch(request) {
      asked.push(new URL(request.url).pathname);
      return new URL(request.url).pathname === "/packs/index.json" ? Response.json(INDEX) : new Response("page");
    },
  };
  const env = { PACKS: bucket(), ASSETS };
  assert.equal(await (await worker.fetch(get({}, "https://sandbox.example.org/"), env, context())).text(), "page");
  const index = await worker.fetch(get({}, "https://sandbox.example.org/packs/index.json"), env, context());
  assert.deepEqual(await index.json(), INDEX);
  const pack = await worker.fetch(get({ Range: "bytes=0-1" }), env, context());
  assert.equal(pack.status, 206);
  const missing = await worker.fetch(get({}, "https://sandbox.example.org/packs/nope/nope.pw"), env, context());
  assert.equal(missing.status, 404);
  assert.deepEqual(asked, ["/", "/packs/index.json", "/packs/index.json"]); // the index once per isolate
});
