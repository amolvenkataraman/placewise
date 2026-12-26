# A public Sandbox on Cloudflare

The [Sandbox](sandbox.md) normally runs on your own machine. Its public build puts the same map on
the internet for anyone to open: the page and a release's packs, on Cloudflare's Workers Paid plan
($5 a month). Nothing of it is deployed yet. This page says how it is built, what it costs, what
it guards against, and what a maintainer does to put it online.

## How it is served

Everything already runs in the page: the wasm engine reads the packs by HTTP Range and makes the
map's tiles ([sandbox.md](sandbox.md#how-it-works)). A public site therefore needs files, ranges
of files, and nothing else. It has no Python, no `/v1` API and nothing that writes.

| Path | Served by | What |
|---|---|---|
| `/`, `/assets/...` | Workers Static Assets | the page's public build (`pnpm build:static` in `web/sandbox`) |
| `/sandbox/state.json`, `/sandbox/catalog.json` | Static Assets | every pack ready to read, and the catalog, in place of the local server's answers |
| `/packs/index.json` | Static Assets | the packs, each with its file, size, `head_bytes` and SHA-256 |
| `/coverage/report.json`, `/decisions/...` | Static Assets | the coverage report and the decision register, read-only |
| `/ATTRIBUTION.md` | Static Assets | the credit, licence and notices of every source the packs cite |
| `/packs/<name>/<file>.pw` | the Worker, from R2 | the packs, by HTTP Range |

The packs can't be static assets. An asset may be at most 25 MiB, and eight packs of 2026.12.1 are
larger, `world` among them. Static Assets also answer a Range request with the whole file. So the
packs go to an R2 bucket, and a small Worker (`web/deploy/cloudflare/src/`) serves them:

- **Only listed files.** It serves only the files `/packs/index.json` lists. Any other path is a
  404 that costs no R2 operation. It reads that index once per isolate from its own assets.
- **One range, or the whole file.** It answers a single range with 206, or the whole file with 200,
  and parses the header as the local server does. A range outside the file is a 416, computed from
  the index's size without touching R2. GET and HEAD only.
- **Cached ranges.** A pack never changes under its name, because the file name carries the
  release. After the first range read of a pack in a Cloudflare location, the whole pack goes into
  that location's cache, and later ranges come from there. A cache that refuses the pack (none on
  the host) is not filled again, so each read then costs only its own range. The query string is not
  part of the cache key.
- **Headers.** `Cache-Control: immutable`, a strong `ETag` (the SHA-256), `nosniff`, and
  `Cross-Origin-Resource-Policy: same-origin`, with no CORS. Another site's page can't read the
  packs, so it can't build on this bucket at our cost.
- **Rate limit.** An optional limit per visitor address and Cloudflare location: 3,000 pack reads a
  minute, about five engaged visits.
- **No logs.** The pack and the byte range of a request say which part of the world a visitor looks
  at, so the Worker keeps none.

wrangler's `run_worker_first: ["/packs/*", "!/packs/index.json"]` sends only the pack files to the
Worker. Everything else is a static asset, served free and without running code.

### What the public build changes

`vite build --mode static` makes the same page with `STATIC` set (`web/sandbox/src/api.ts`):

- it reads the `.json` files above instead of `/sandbox/state` and `/sandbox/catalog`;
- the state's mode is `static`: there is no start screen, nothing to agree to, and no **Fetch all**
  or **Remove fetched**. A POST is refused in the page before it is sent;
- the engine is `wasm-only`. With no `/v1` behind the page, a browser that can't run the wasm engine
  in a Worker is told so; nothing falls back;
- the map's credit line links `/ATTRIBUTION.md`, and adds "© OpenStreetMap contributors, ODbL"
  when the site serves a share-alike pack;
- the Data tab says the packs are read from the site, and that share-alike packs aren't published
  there (unless they are).

The local Sandbox is unchanged: `pnpm build` makes it exactly as before.

`python -m placewise.tools.sandbox_site` writes the site's data files from a folder of packs. It
reuses the local server's own code for the catalog, the index and the page's
Content-Security-Policy. It refuses a pack whose folder holds an `index-v3.json` that lists it
otherwise. It leaves share-alike packs out unless given `--share-alike`. Beside the site it writes
`uploads.json`, which names the packs to put in R2 and is never published itself, since it holds
this machine's paths.

## Limits and prices

From Cloudflare's documentation, read on 2026-12-26:

| What | Workers Paid | Source |
|---|---|---|
| Plan | $5 a month minimum, including the allotments below | [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/) |
| Requests | 10 million a month, then $0.30 per million | same |
| CPU time | 30 million CPU-ms a month, then $0.02 per million ms; up to 30 s per request (5 min configurable) | same; [limits](https://developers.cloudflare.com/workers/platform/limits/) |
| Data transfer | "no additional charges for data transfer (egress) or throughput (bandwidth)" | [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/) |
| Spending | a spending limit that stops invocations at a threshold, or an e-mail alert | same |
| Memory, script | 128 MB per isolate; 64 MiB script | [limits](https://developers.cloudflare.com/workers/platform/limits/) |
| Static Assets | 100,000 files per version, 25 MiB each; requests free and unlimited; **no Range support** (a Range request gets the whole file, 200) | [limits](https://developers.cloudflare.com/workers/platform/limits/); [billing and limitations](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) |
| `_headers` | 100 rules | [headers](https://developers.cloudflare.com/workers/static-assets/headers/) |
| R2 storage | $0.015 per GB-month ($0.0185 from 2027); 10 GB-month free | [R2 pricing](https://developers.cloudflare.com/r2/pricing/) |
| R2 operations | Class A (writes) $4.50 per million, 1 million free; Class B (reads) $0.36 per million, 10 million free; egress free | same |
| R2 objects | 5 GiB in one PUT; `get()` takes `{offset, length}` | [R2 limits](https://developers.cloudflare.com/r2/platform/limits/); [Workers API](https://developers.cloudflare.com/r2/api/workers/workers-api-reference/) |
| Cache API | objects up to 512 MB; `put` refuses a 206, `match` with a Range answers 206 from a stored 200; one location's cache only; works on a custom domain | [Cache API](https://developers.cloudflare.com/workers/runtime-apis/cache/); [how the cache works](https://developers.cloudflare.com/workers/reference/how-the-cache-works/) |
| Workers run before the cache | a request a Worker answers from its cache is still a billed request | [how the cache works](https://developers.cloudflare.com/workers/reference/how-the-cache-works/) |
| Rate limiting binding | `limit` per 10 or 60 s, counted per location, approximate; no price stated | [rate limit](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) |
| WAF rate limiting rules | Free plan: 1 rule (10 s); Pro: 2 | [WAF rate limiting](https://developers.cloudflare.com/waf/rate-limiting-rules/) |
| DDoS protection | unmetered, layers 3 to 7, every plan | [DDoS protection](https://developers.cloudflare.com/ddos-protection/) |

### What it holds

- **Packs.** Release 2026.12.1 has 279 packs, 730 MB: 30 country and region packs (241 MB), 229
  names packs (237 MB), 11 postcode packs (70 MB), parks, water, notable places, towns, `world` and
  `world-admin`. The largest is `can`, 45 MB. Leaving out the share-alike packs saves 39 MB. Two
  releases side by side, 1.5 GB, stay inside R2's free 10 GB.
- **The page.** 27 files, 6.1 MB, with the decision register. The wasm engine is 2.6 MB (861 KB
  gzipped) and the page's scripts about 2 MB. All of it is free to serve.

### What a visit asks

`pnpm requests` (`web/sandbox/scripts/requests.mjs`) drives a fresh Chromium, 1280 × 800, through
a visit. It ran against the public build as `web/deploy/cloudflare/scripts/serve.mjs` serves it,
over 2026.12.1's world packs and the US and Canada packs:

| Step | Pack reads | Pack MB |
|---|---|---|
| open the world | 67 | 5.4 |
| pan to North America (zoom 3.5) | 57 | 3.5 |
| New York, zoom 10 | 79 | 11.1 |
| resolve a point there | 112 | 11.5 |
| zoom 13 in Manhattan | 0 | 0 |
| Toronto, zoom 9 | 71 | 4.5 |
| resolve a point there | 24 | 1.5 |
| search Vancouver | 133 | 15.0 |
| back out to the world | 6 | 1.2 |
| **the whole visit, about a minute** | **549** | **53.7** |

The page's own 14 files are static assets. So a glance at the world is about 125 billed requests,
and an engaged minute about 550. Every one is a Worker request. Each that misses the cache is also
one R2 Class B operation, whatever its size, because bytes are free. A returning visitor's browser
keeps the ranges it read (they are `immutable`), so a second visit asks for less.

### What it costs

The estimate assumes 70% of visits are glances (125 reads) and 30% are engaged (550): about 250
pack reads a visit. CPU per request was not measured on Cloudflare. The Worker parses a header and
streams a body, so 1 to 2 ms is assumed.

| Visits a month | Worker requests | Requests over 10 M | R2 reads, no cache hits | R2 reads, 80% cache hits | Monthly |
|---|---|---|---|---|---|
| 10,000 | 2.5 M | 0 | 2.5 M (free) | 0.5 M (free) | **$5.00** |
| 10,000, all engaged | 5.5 M | 0 | 5.5 M (free) | 1.1 M (free) | **$5.00** |
| 100,000 | 25 M | 15 M: $4.50 | 25 M: $5.40 | 5 M (free) | **$9.50** with the cache, $14.90 without |
| 100,000, all engaged | 55 M | 45 M: $13.50 | 55 M: $16.20 | 11 M: $0.36 | **$18.86** with the cache, $34.70 without |

Each row includes the $5 plan. CPU adds nothing at 10,000 visits; at 2 ms a request it adds $0.40
at 100,000 visits and $1.60 in the last row. Storage stays free under 10 GB. Uploading
a release is 279 Class A operations, inside the free million. Filling the caches costs one R2 read
per pack per Cloudflare location, a few thousand a month. Set the account's Workers spending limit
(above) at, say, $30, so a flood stops at a known bill.

**Cheaper at scale.** Packs on a custom domain bound directly to the R2 bucket (for example
`packs.example.org`, with a Cache Everything rule) are served by Cloudflare's CDN without a Worker.
They make no Worker requests, and R2 reads only on cache misses; the CDN serves ranges of cached
files up to 512 MB. At 100,000 visits that stays near $5. The cost is a second origin. Give
`--packs-url https://packs.example.org/` (the policy's `connect-src` takes it in), and the bucket
needs a CORS rule for the site's origin: GET and HEAD, the `Range` header, exposing
`Content-Range`, `Content-Length` and `ETag`. That setup has no rate limit of the Worker's (only the
zone's WAF rule) and no allow-list. Change to it once the Worker requests cost more than about $10 a
month.

## The threat model

| Threat | What stops it |
|---|---|
| Someone makes the site fetch, delete or write | Nothing on the site does. No POST path exists; the Worker answers GET and HEAD only and never calls `put` or `delete` on the bucket. The page refuses to send a POST in the public build |
| Reading other files from the bucket, or `..` in a path | The Worker serves only the keys `/packs/index.json` lists; names and files must match `[a-z0-9-]` and `*.pw`, with no `..`. Anything else is a 404 without an R2 read |
| Cost amplification | No R2 read for an unknown file, a bad range or a HEAD. The query string is left out of the cache key, so random queries can't force misses. Several ranges get the whole file: one read. A large range costs the same as a small one. Per-address rate limit, unmetered DDoS protection and the account's spending limit back this up |
| Other sites using the packs from the visitor's browser | No CORS, and `Cross-Origin-Resource-Policy: same-origin` |
| Script injection | The local server's Content-Security-Policy in `_headers`: `default-src 'self'`, scripts only from the site (`'wasm-unsafe-eval'` for the engine), `connect-src` the site and the imagery hosts. Data text is escaped by React. `nosniff` everywhere; `ATTRIBUTION.md` goes out as `text/markdown` |
| Framing, opener and feature abuse | `frame-ancestors 'none'`, `Cross-Origin-Opener-Policy: same-origin`, a `Permissions-Policy` that turns off the camera, microphone, geolocation, payment and USB; HSTS |
| A damaged or altered pack published | The tool checks each pack against the release's `index-v3.json` beside it. The engine checks every frame it reads against the pack's hashes |
| Secrets | None on the site. An imagery key is typed by the visitor, kept in their browser and sent only to its provider |
| A stale release | Pack files are immutable and named by release. `index.json` and the page are revalidated, so a new deploy is what visitors get next |

**Not covered.** A distributed flood within each address's limit is DDoS territory: Cloudflare's
protection and the spending limit are the answer. If the Workers rate limiting binding isn't
available on the account, drop `ratelimits` from `wrangler.jsonc`; the Worker runs without it.

## Licences when the packs are public

Publishing the packs is distributing them, and showing the map is a public display of the data.

- **Attribution-only sources** (every source of the default packs) ask for their credit and
  notices. The site serves `ATTRIBUTION.md` for exactly the sources its packs cite, linked from the
  map's credit line. The Data tab's Sources view lists each source's licence and credit, and every
  answer names its sources.
- **Share-alike packs** (`-sa`, OpenStreetMap under the ODbL) are left out by default. With
  `--share-alike`, the duties of a public server apply ([share-alike.md](share-alike.md#your-duties-when-you-use-them)).
  The credit "© OpenStreetMap contributors, ODbL" appears in the map's credit line. Each pack stays
  ODbL, unmodified, and is offered: its file can be downloaded whole at its URL, and it is the
  release's own asset. `ATTRIBUTION.md` carries the ODbL's notice. Don't publish a modified `-sa`
  pack.
- **Imagery** is off until a visitor chooses it, and is fetched from the provider by their browser
  under the provider's terms ([sandbox.md](sandbox.md#the-tabs)). MapTiler's free plan is
  non-commercial and is the visitor's own key.

## Privacy

The site sets no cookies, has no analytics and keeps no request logs (`observability` off in
`wrangler.jsonc`). Cloudflare, as the host, sees each request's address and path. A pack request
says which country a visitor looks at, and its byte range roughly where. Imagery tiles go to the
chosen provider. Coordinates are never sent anywhere: lookups run in the page.

## Putting it online

What a maintainer does, with their own Cloudflare account. Nothing in CI deploys.

1. **Account.** Workers Paid ($5 a month), and R2 enabled. Set a Workers spending limit. Create the
   bucket: `npx wrangler r2 bucket create placewise-packs`.
2. **Domain.** Add the zone to Cloudflare, and set `routes` in `web/deploy/cloudflare/wrangler.jsonc`
   to the host, for example `sandbox.example.org` with `custom_domain: true`. The Cache API needs a
   custom domain; `workers.dev` is off.
3. **The release.** Download it into a folder with its `index-v3.json`, so the tool checks each
   pack. Then, in `web/deploy/cloudflare`:

   ```sh
   node scripts/prepare.mjs --packs ~/releases/2026.12.1 --decisions ../placewise-data/decisions
   node scripts/upload.mjs           # a dry run: what it would put
   node scripts/upload.mjs --yes     # the packs into R2 (wrangler r2 object put)
   npx wrangler deploy               # the page, the data files and the Worker
   ```

   `prepare.mjs` checks the site against the asset limits. `upload.mjs` skips a pack it put before
   with the same SHA-256 and never deletes. Remove an old release's packs from the bucket once no
   deployed page names them.
4. **Check.** Open the site, then the Data tab's Packs view, then a city; `curl -sI -H 'Range:
   bytes=0-9' https://<host>/packs/world/world-2026.12.1.pw` answers 206. Optionally add a WAF rate
   limiting rule on `/packs/*` as a second limit.

## Trying it locally

`node web/deploy/cloudflare/scripts/serve.mjs --site web/deploy/cloudflare/dist/site` serves the
prepared site as Cloudflare would. It runs the Worker in front of a bucket made of the files
`uploads.json` names, on loopback only. With `--count FILE` it writes how many requests reached the
Worker and how many bucket reads they made.

Tests:

- `pnpm test` in `web/deploy/cloudflare`: the Worker's Range parsing, headers, allow-list, methods,
  cache and rate limit;
- `e2e/static.spec.ts` in `pnpm smoke`: the public build over a synthetic release, through the
  Worker. It reads only files and ranges, sends no POST and no `/v1`, and answers a point;
- `tests/service/sandbox/test_sandbox_site.py`: the site's files.
