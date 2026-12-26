// The packs of a public Sandbox, out of an R2 bucket by HTTP Range (docs/deploy-cloudflare.md).
//
// Workers Static Assets serve the page but answer a Range request with the whole file, and a pack
// is larger than an asset may be (25 MiB), so /packs/<name>/<file> comes here instead. Only the
// pack files the site's own /packs/index.json lists are served: anything else is a 404 that costs
// no R2 operation. Packs never change under a name (the file name carries the release), so a range
// is answered from this data centre's cache when it holds the pack, and the pack is put there
// after the first range read from R2. Nothing is logged: the pack and the bytes asked for say
// which part of the world a visitor looks at.

/** What the Worker needs of an R2 bucket binding (`R2Bucket`). */
export interface Bucket {
  get(key: string, options?: { range?: { offset: number; length: number } }): Promise<{ body: ReadableStream } | null>;
}

/** What it needs of the Cache API (`caches.default`). */
export interface PackCache {
  match(request: Request): Promise<Response | undefined>;
  put(request: Request, response: Response): Promise<void>;
}

/** The Workers rate limiting binding. */
export interface Limiter {
  limit(options: { key: string }): Promise<{ success: boolean }>;
}

export interface Env {
  PACKS: Bucket;
  ASSETS: { fetch(request: Request): Promise<Response> };
  LIMITER?: Limiter;
}

export interface Context {
  waitUntil(promise: Promise<unknown>): void;
}

/** A pack file the site publishes: its size and SHA-256 (the index's), and its key in R2. */
export interface Published {
  key: string;
  size: number;
  sha256?: string;
}

export const PACKS_PREFIX = "/packs/";
export const INDEX_PATH = "/packs/index.json";
const NAME = /^[a-z0-9][a-z0-9-]{0,63}$/;
const FILE = /^[a-z0-9][a-z0-9._-]{0,127}\.pw$/;
/** Pack files never change under their name: a year, and never revalidated. */
const IMMUTABLE = "public, max-age=31536000, immutable";

/** The R2 key `/packs/<name>/<file>` names, or null when the path isn't one a pack file can have. */
export function packKey(pathname: string): string | null {
  if (!pathname.startsWith(PACKS_PREFIX)) return null;
  const parts = pathname.slice(PACKS_PREFIX.length).split("/");
  if (parts.length !== 2 || !NAME.test(parts[0]) || !FILE.test(parts[1]) || parts[1].includes("..")) return null;
  return `packs/${parts[0]}/${parts[1]}`;
}

/** The pack files `/packs/index.json` lists under this site's /packs/, by R2 key. A pack whose `url`
 * is elsewhere (packs on another host) isn't the Worker's to serve. */
export function published(index: unknown): Map<string, Published> {
  const out = new Map<string, Published>();
  const packs = (index as { packs?: unknown })?.packs;
  if (!Array.isArray(packs)) return out;
  for (const p of packs as { name?: unknown; url?: unknown; file?: unknown; size?: unknown; sha256?: unknown }[]) {
    if (typeof p.name !== "string" || typeof p.file !== "string" || typeof p.size !== "number") continue;
    if ((p.url ?? `${PACKS_PREFIX}${p.name}/`) !== `${PACKS_PREFIX}${p.name}/`) continue;
    const key = packKey(`${PACKS_PREFIX}${p.name}/${p.file}`);
    if (key) out.set(key, { key, size: p.size, sha256: typeof p.sha256 === "string" ? p.sha256 : undefined });
  }
  return out;
}

/** A byte range [start, end) of a file of `size` bytes. */
export interface Span {
  start: number;
  end: number;
}

/** The one range a `Range` header asks of a file of `size` bytes: null to send the whole file (no
 * header, another unit, several ranges or bad syntax, which RFC 9110 lets a server ignore), or
 * "unsatisfiable" (416). As the local server's (src/placewise/service/sandbox/files.py). */
export function byteRange(header: string | null, size: number): Span | null | "unsatisfiable" {
  if (!header) return null;
  const at = header.indexOf("=");
  if (at < 0 || header.slice(0, at).trim().toLowerCase() !== "bytes") return null;
  const spec = header.slice(at + 1).trim();
  const m = /^(\d*)-(\d*)$/.exec(spec);
  if (!m || (!m[1] && !m[2])) return null;
  if (!m[1]) {
    const n = Number(m[2]);
    if (n === 0 || size === 0) return "unsatisfiable";
    return { start: Math.max(0, size - n), end: size };
  }
  const start = Number(m[1]);
  if (m[2] && Number(m[2]) < start) return null;
  if (start >= size) return "unsatisfiable";
  return { start, end: m[2] ? Math.min(size, Number(m[2]) + 1) : size };
}

/** The headers a pack file (or a range of it) goes out with. */
export function packHeaders(file: Published, span: Span | null): Headers {
  const headers = new Headers({
    "Content-Type": "application/octet-stream",
    "Accept-Ranges": "bytes",
    "Cache-Control": IMMUTABLE,
    "X-Content-Type-Options": "nosniff",
    // the bytes are for this site's own page: another site's page can't read them (no CORS
    // either), so it can't build on this bucket at our cost
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
  });
  if (file.sha256) headers.set("ETag", `"${file.sha256}"`);
  const [start, end] = span ? [span.start, span.end] : [0, file.size];
  headers.set("Content-Length", String(end - start));
  if (span) headers.set("Content-Range", `bytes ${start}-${end - 1}/${file.size}`);
  return headers;
}

function refuse(status: number, message: string, headers: Record<string, string> = {}): Response {
  return new Response(`${message}\n`, {
    status,
    headers: { "Content-Type": "text/plain; charset=utf-8", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", ...headers },
  });
}

/** Puts are in flight here already: one isolate fills a pack into the cache once. */
const filling = new Set<string>();
/** Caches that refused a pack (none on this host, or too small): not filled again, or every range
 * read would read the whole pack from R2 as well. */
const refused = new WeakSet<PackCache>();

/** Reads the whole pack from R2 into this data centre's cache, under its URL without a query. */
async function fill(cache: PackCache, bucket: Bucket, file: Published, cacheKey: string) {
  if (filling.has(cacheKey) || refused.has(cache)) return;
  filling.add(cacheKey);
  try {
    const whole = await bucket.get(file.key);
    if (!whole) return;
    await cache.put(new Request(cacheKey), new Response(whole.body, { status: 200, headers: packHeaders(file, null) }));
  } catch {
    // a cache that can't take it: later reads go to R2 for their range only
    refused.add(cache);
  } finally {
    filling.delete(cacheKey);
  }
}

/** Answers a request for `/packs/<name>/<file>`. `files`: the published pack files; `cache`: this
 * data centre's (undefined where there is none). */
export async function servePack(
  request: Request,
  env: Env,
  ctx: Context,
  files: Map<string, Published>,
  cache: PackCache | undefined,
): Promise<Response> {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return refuse(405, "Use GET or HEAD.", { Allow: "GET, HEAD" });
  }
  const url = new URL(request.url);
  const key = packKey(url.pathname);
  const file = key ? files.get(key) : undefined;
  if (!file) return refuse(404, "No such pack file.");
  if (env.LIMITER) {
    const who = request.headers.get("CF-Connecting-IP") ?? "unknown";
    const { success } = await env.LIMITER.limit({ key: who });
    if (!success) return refuse(429, "Too many requests: wait a few seconds.", { "Retry-After": "10" });
  }
  let span = byteRange(request.headers.get("Range"), file.size);
  if (span === "unsatisfiable") return refuse(416, "The range is outside the file.", { "Content-Range": `bytes */${file.size}` });
  const ifRange = request.headers.get("If-Range");
  if (span && ifRange !== null && (!file.sha256 || ifRange !== `"${file.sha256}"`)) span = null; // a stale copy: all of it
  const whole = span !== null && span.start === 0 && span.end === file.size;
  if (whole) span = null;
  const headers = packHeaders(file, span);
  const status = span ? 206 : 200;
  if (request.method === "HEAD") return new Response(null, { status, headers });

  // the query never reaches the cache key: a random one can't make every read a miss
  const cacheKey = `${url.origin}${url.pathname}`;
  if (cache) {
    try {
      const asked = new Request(cacheKey, { headers: span ? { Range: `bytes=${span.start}-${span.end - 1}` } : {} });
      const hit = await cache.match(asked);
      if (hit && hit.status === status) return new Response(hit.body, { status, headers });
    } catch {
      // no usable cache here: R2 answers
    }
  }
  const object = await env.PACKS.get(file.key, span ? { range: { offset: span.start, length: span.end - span.start } } : undefined);
  if (!object) return refuse(404, "No such pack file.");
  if (cache) ctx.waitUntil(fill(cache, env.PACKS, file, cacheKey));
  return new Response(object.body, { status, headers });
}
