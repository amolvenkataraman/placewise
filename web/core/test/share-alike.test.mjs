// Share-alike (`-sa`, ODbL) packs are opt-in (docs/share-alike.md): `openPacks` refuses one unless
// `shareAlike: true`, as the Python package's data.share_alike does.
//
//   PLACEWISE_PACKS   directory of <name>-<version> packs holding a schema-2 world pack directory
//                     (without it the pack test skips); its pack.json is renamed `world-sa` here
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, openSync, readSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import { init, isShareAlike, openPacks } from "../dist/index.js";

test("a pack is share-alike by its -sa name", () => {
  assert.ok(isShareAlike("rus-sa") && isShareAlike("world-sa"));
  assert.ok(!isShareAlike("rus") && !isShareAlike("usa-sales"));
});

function worldDir(root) {
  const dirs = readdirSync(root).filter((d) => /^world-\d/.test(d) && existsSync(join(root, d, "pack.json")));
  return dirs.length ? join(root, dirs.sort().at(-1)) : undefined;
}

const PACKS = process.env.PLACEWISE_PACKS;
const world = PACKS ? worldDir(PACKS) : undefined;

test("openPacks refuses a -sa pack unless shareAlike is set", { skip: world ? false : "no schema-2 world pack in PLACEWISE_PACKS" }, async () => {
  await init(readFileSync(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url)));
  const manifest = JSON.parse(readFileSync(join(world, "pack.json"), "utf8"));
  const renamed = new TextEncoder().encode(JSON.stringify({ ...manifest, name: "world-sa" }));
  const fds = new Map();
  const source = () => ({
    packJson: renamed,
    read(path, offset, length) {
      if (!fds.has(path)) fds.set(path, openSync(join(world, path), "r"));
      const out = new Uint8Array(length);
      let done = 0;
      while (done < length) done += readSync(fds.get(path), out, done, length - done, offset + done);
      return out;
    },
  });
  await assert.rejects(openPacks([source()]), /world-sa: share-alike packs .* shareAlike: true/);
  const engine = await openPacks([source()], { shareAlike: true });
  assert.deepEqual((await engine.packs()).map((p) => p.name), ["world-sa"]);
});
