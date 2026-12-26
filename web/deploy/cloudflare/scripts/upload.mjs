// Puts the packs dist/uploads.json lists into the R2 bucket, under packs/<name>/<file>, with
// `wrangler r2 object put` (docs/deploy-cloudflare.md). A dry run unless --yes: it prints what it
// would put. A pack put before with the same SHA-256 (dist/uploaded.json) is skipped. It never
// deletes: an earlier release's packs stay until you remove them.
//
//   node scripts/upload.mjs [--bucket placewise-packs] [--yes]

import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";

const here = resolve(import.meta.dirname, "..");
const { values: args } = parseArgs({
  options: { bucket: { type: "string", default: "placewise-packs" }, yes: { type: "boolean", default: false } },
});
const uploads = JSON.parse(readFileSync(join(here, "dist", "uploads.json"), "utf8"));
if (uploads.packs_url !== "/packs/") {
  console.log(`note: the index points at ${uploads.packs_url}; put the packs where that serves them from`);
}
const record = join(here, "dist", "uploaded.json");
const done = existsSync(record) ? JSON.parse(readFileSync(record, "utf8")) : {};
const todo = uploads.files.filter((f) => done[`${args.bucket}/${f.key}`] !== f.sha256);
const mb = (n) => (n / 1e6).toFixed(1);
console.log(`${uploads.files.length} packs of release ${uploads.release}; ${todo.length} to put (${mb(todo.reduce((s, f) => s + f.size, 0))} MB)`);

for (const f of todo) {
  const argv = [
    "wrangler", "r2", "object", "put", `${args.bucket}/${f.key}`, "--remote", "--file", f.path,
    "--content-type", "application/octet-stream", "--cache-control", "public, max-age=31536000, immutable",
  ];
  if (!args.yes) {
    console.log(`would run: npx ${argv.join(" ")}`);
    continue;
  }
  const put = spawnSync("npx", argv, { stdio: "inherit" });
  if (put.status !== 0) process.exit(put.status ?? 1);
  done[`${args.bucket}/${f.key}`] = f.sha256;
  writeFileSync(record, JSON.stringify(done, null, 1) + "\n");
}
if (!args.yes && todo.length) console.log("a dry run: nothing was put. Run again with --yes to upload.");
