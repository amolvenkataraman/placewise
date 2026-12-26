// The public Sandbox as Cloudflare would serve it, on this machine, for the browser tests and for
// measuring what a visit asks of the Worker: the site's folder as the static assets (with its
// _headers), and the Worker (src/worker.ts, as deployed) in front of a bucket read from the files
// uploads.json names. No Cloudflare account, no network: it listens on loopback only.
//
//   node scripts/serve.mjs --site dist/site [--uploads dist/uploads.json] [--port 8790] [--count FILE]
//
// --count writes, when the server stops (SIGINT or SIGTERM), how many requests reached the Worker
// and the assets, and how many bucket reads they made.

import { createReadStream, existsSync, readFileSync, statSync, writeFileSync } from "node:fs";
import http from "node:http";
import { extname, join, resolve } from "node:path";
import { Readable } from "node:stream";
import { parseArgs } from "node:util";

import worker from "../src/worker.ts";

const { values: args } = parseArgs({
  options: {
    site: { type: "string" },
    uploads: { type: "string" },
    port: { type: "string", default: "8790" },
    count: { type: "string" },
  },
});
if (!args.site) throw new Error("give --site: the folder placewise.tools.sandbox_site wrote");
const site = resolve(args.site);
const uploads = JSON.parse(readFileSync(args.uploads ?? join(site, "..", "uploads.json"), "utf8"));
const keys = new Map(uploads.files.map((f) => [f.key, f.path]));

const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".wasm": "application/wasm", ".woff2": "font/woff2", ".md": "text/plain; charset=utf-8",
  ".svg": "image/svg+xml", ".png": "image/png",
};

/** _headers as Cloudflare reads it: a path pattern (a trailing * matches the rest), then its headers. */
function readHeaders(file) {
  const rules = [];
  if (!existsSync(file)) return rules;
  for (const line of readFileSync(file, "utf8").split("\n")) {
    if (!line.trim() || line.trim().startsWith("#")) continue;
    if (!/^\s/.test(line)) rules.push({ pattern: line.trim(), headers: [] });
    else rules.at(-1)?.headers.push(line.trim().split(/:\s*(.*)/s).slice(0, 2));
  }
  return rules;
}
const rules = readHeaders(join(site, "_headers"));
const matches = (pattern, path) => (pattern.endsWith("*") ? path.startsWith(pattern.slice(0, -1)) : path === pattern);

const counts = { worker: 0, assets: 0, bucketReads: 0, bucketBytes: 0, packRanges: 0 };

/** The static assets: a file of the site, or a 404. */
const ASSETS = {
  async fetch(request) {
    const { pathname } = new URL(request.url);
    const parts = decodeURIComponent(pathname).split("/").filter(Boolean);
    if (parts.some((p) => p.startsWith(".") || p === "_headers")) return new Response("Not found", { status: 404 });
    let file = join(site, ...parts);
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
    if (!existsSync(file) || !statSync(file).isFile()) return new Response("Not found", { status: 404 });
    const headers = new Headers({ "Content-Type": TYPES[extname(file)] ?? "application/octet-stream" });
    for (const rule of rules) if (matches(rule.pattern, pathname)) for (const [k, v] of rule.headers) headers.set(k, v);
    return new Response(request.method === "HEAD" ? null : readFileSync(file), { headers });
  },
};

/** The bucket: the files uploads.json names, by key. */
const PACKS = {
  async get(key, options) {
    const path = keys.get(key);
    if (!path) return null;
    const size = statSync(path).size;
    const { offset = 0, length = size - offset } = options?.range ?? {};
    counts.bucketReads++;
    counts.bucketBytes += length;
    return { body: Readable.toWeb(createReadStream(path, { start: offset, end: offset + length - 1 })) };
  },
};

const server = http.createServer(async (req, res) => {
  const url = `http://${req.headers.host ?? "127.0.0.1"}${req.url}`;
  const headers = new Headers();
  for (const [k, v] of Object.entries(req.headers)) if (typeof v === "string") headers.set(k, v);
  const request = new Request(url, { method: req.method, headers });
  const { pathname } = new URL(url);
  // wrangler.jsonc's run_worker_first: the pack files, not the index
  const first = pathname.startsWith("/packs/") && pathname !== "/packs/index.json";
  if (first) {
    counts.worker++;
    if (request.headers.has("Range")) counts.packRanges++;
  } else counts.assets++;
  const waiting = [];
  try {
    const response = first ? await worker.fetch(request, { PACKS, ASSETS }, { waitUntil: (p) => waiting.push(p) }) : await ASSETS.fetch(request);
    res.writeHead(response.status, Object.fromEntries(response.headers));
    if (response.body) Readable.fromWeb(response.body).pipe(res);
    else res.end();
  } catch (error) {
    res.writeHead(500).end(String(error));
  }
});

const stop = () => {
  if (args.count) writeFileSync(args.count, JSON.stringify(counts) + "\n");
  server.close();
  process.exit(0);
};
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
server.listen(Number(args.port), "127.0.0.1", () => {
  console.log(`public Sandbox (local stand-in for Cloudflare): http://127.0.0.1:${server.address().port}/`);
});
