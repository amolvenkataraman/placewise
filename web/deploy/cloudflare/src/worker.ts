// The public Sandbox on Cloudflare (docs/deploy-cloudflare.md): Workers Static Assets serve the page,
// its data files and /packs/index.json without running this code (wrangler.jsonc's
// `run_worker_first` sends only the pack files here), and this Worker serves the pack files out
// of R2 by HTTP Range (packs.ts). It writes nothing, fetches nothing from anywhere else and keeps
// no logs.

import { type Context, type Env, INDEX_PATH, PACKS_PREFIX, type PackCache, type Published, published, servePack } from "./packs.ts";

/** The pack files this deploy publishes, read once per isolate from its own static assets (the
 * assets of one deploy never change). */
let files: Promise<Map<string, Published>> | null = null;

function publishedFiles(env: Env, request: Request): Promise<Map<string, Published>> {
  files ??= env.ASSETS.fetch(new Request(new URL(INDEX_PATH, request.url)))
    .then(async (response) => {
      if (!response.ok) throw new Error(`${INDEX_PATH} answered ${response.status}`);
      return published(await response.json());
    })
    .catch((error: unknown) => {
      files = null; // ask again next time
      throw error;
    });
  return files;
}

export default {
  async fetch(request: Request, env: Env, ctx: Context): Promise<Response> {
    const { pathname } = new URL(request.url);
    if (!pathname.startsWith(PACKS_PREFIX) || pathname === INDEX_PATH) return env.ASSETS.fetch(request);
    let list: Map<string, Published>;
    try {
      list = await publishedFiles(env, request);
    } catch {
      return new Response("The site's pack index can't be read.\n", { status: 503, headers: { "Retry-After": "30", "Cache-Control": "no-store" } });
    }
    const cache = (globalThis as { caches?: { default?: PackCache } }).caches?.default;
    return servePack(request, env, ctx, list, cache);
  },
};
