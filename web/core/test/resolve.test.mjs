// The pack resolver (#21) in wasm against the cross-client matrix (tests/store/resolve/
// resolve-matrix.json): every preference set resolves to what the Python package and the Rust
// crate give, refusals included.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { ResolveError, init, resolvePacks } from "../dist/index.js";

const matrix = JSON.parse(
  readFileSync(new URL("../../../tests/store/resolve/resolve-matrix.json", import.meta.url), "utf8"),
);

test("resolvePacks gives the matrix's resolution for every case", async () => {
  await init(readFileSync(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url)));
  assert.ok(matrix.cases.length > 250);
  for (const [i, c] of matrix.cases.entries()) {
    const index = matrix.indexes[c.index];
    let got;
    try {
      got = resolvePacks(index, c.preferences, c.installed, { allowReplace: c.allow_replace });
    } catch (e) {
      assert.ok(e instanceof ResolveError, `case ${i}: ${e}`);
      got = { error: e.message, mixed_version: e.mixedVersion };
    }
    assert.deepEqual(got, c.expected, `case ${i}: ${JSON.stringify(c.preferences)}`);
  }
});
