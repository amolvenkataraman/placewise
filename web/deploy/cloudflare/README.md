# The public Sandbox on Cloudflare

The Sandbox's public build on Workers Static Assets, and a Worker that serves the packs out of R2 by
HTTP Range. [docs/deploy-cloudflare.md](../../../docs/deploy-cloudflare.md) has how it works, what it
costs, its threat model and the steps to put it online.

| File | What |
|---|---|
| `src/packs.ts`, `src/worker.ts` | the Worker: pack files by range, from the cache or R2; everything else to the assets |
| `wrangler.jsonc` | the deploy: assets, bucket, rate limit, route |
| `scripts/prepare.mjs` | builds the page and writes `dist/site` and `dist/uploads.json` |
| `scripts/upload.mjs` | puts the packs in R2 (a dry run without `--yes`) |
| `scripts/serve.mjs` | the site as Cloudflare would serve it, on this machine |
| `test/` | `pnpm test` |
