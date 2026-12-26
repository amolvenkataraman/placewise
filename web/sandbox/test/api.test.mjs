// Where the page reads its documents (src/api.ts): the local server's paths, or the static files of
// the public build. Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";

import { STATIC, endpoints, postForget, postPacks, postStart } from "../src/api.ts";

test("the public build reads static files, and the local one the server's paths", () => {
  assert.deepEqual(endpoints(false), { state: "/sandbox/state", catalog: "/sandbox/catalog", index: "/packs/index.json" });
  assert.deepEqual(endpoints(true), { state: "/sandbox/state.json", catalog: "/sandbox/catalog.json", index: "/packs/index.json" });
  assert.equal(STATIC, false); // outside Vite's --mode static
});

test("the local build asks its server to fetch and forget, with a JSON body", async () => {
  const asked = [];
  const fetched = globalThis.fetch;
  globalThis.fetch = async (path, init) => (asked.push([path, init.method, init.body]), Response.json({ mode: "cache" }));
  try {
    await postStart();
    await postPacks(["usa"], false, ["can"]);
    await postForget(["usa"]);
  } finally {
    globalThis.fetch = fetched;
  }
  assert.deepEqual(asked, [
    ["/sandbox/start", "POST", "{}"],
    ["/sandbox/packs", "POST", '{"names":["usa"],"retry":false,"ahead":["can"]}'],
    ["/sandbox/forget", "POST", '{"names":["usa"]}'],
  ]);
});
