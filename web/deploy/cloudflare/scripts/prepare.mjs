// The public Sandbox's static assets in dist/site, and dist/uploads.json, the packs to put in R2
// (docs/deploy-cloudflare.md). Builds the page's public build, then writes the site with
// placewise.tools.sandbox_site; checks it against the Workers Static Assets limits. Touches no
// account and no network.
//
//   node scripts/prepare.mjs --packs DIR [--packs DIR ...] [--decisions DIR] [--coverage FILE]
//                            [--packs-url URL] [--share-alike]

import { spawnSync } from "node:child_process";
import { readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";

const here = resolve(import.meta.dirname, "..");
const web = resolve(here, "..", "..");
const root = resolve(web, "..");
const { values: args } = parseArgs({
  options: {
    packs: { type: "string", multiple: true },
    decisions: { type: "string" },
    coverage: { type: "string" },
    "packs-url": { type: "string" },
    "share-alike": { type: "boolean", default: false },
  },
});
if (!args.packs?.length) throw new Error("give --packs: a folder of a release's .pw packs");

// Workers Static Assets, Workers Paid (developers.cloudflare.com/workers/platform/limits/)
const MAX_FILES = 100_000;
const MAX_FILE = 25 * 1024 * 1024;

function run(command, argv, cwd) {
  console.log(`$ ${command} ${argv.join(" ")}`);
  const done = spawnSync(command, argv, { cwd, stdio: "inherit" });
  if (done.status !== 0) process.exit(done.status ?? 1);
}

run("pnpm", ["--filter", "placewise-sandbox", "build:static"], web);
const site = join(here, "dist", "site");
const tool = ["run", "python", "-m", "placewise.tools.sandbox_site", "--out", site, "--web", join(web, "sandbox", "dist", "static")];
tool.push("--packs", ...args.packs.map((p) => resolve(p)));
if (args.decisions) tool.push("--decisions", resolve(args.decisions));
if (args.coverage) tool.push("--coverage", resolve(args.coverage));
if (args["packs-url"]) tool.push("--packs-url", args["packs-url"]);
if (args["share-alike"]) tool.push("--share-alike");
run("uv", tool, root);

const files = [];
const walk = (dir) => {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) walk(path);
    else files.push({ path, size: statSync(path).size });
  }
};
walk(site);
const large = files.filter((f) => f.size > MAX_FILE);
const total = files.reduce((s, f) => s + f.size, 0);
console.log(`${site}: ${files.length} files, ${(total / 1e6).toFixed(1)} MB (the limits: ${MAX_FILES} files, 25 MiB each)`);
if (files.length > MAX_FILES || large.length) {
  for (const f of large) console.error(`over 25 MiB: ${f.path}`);
  process.exit(1);
}
console.log("next: node scripts/upload.mjs (a dry run; --yes to upload), then wrangler deploy");
