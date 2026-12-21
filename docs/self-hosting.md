# Self-hosting placewise

`placewise serve` runs the HTTP JSON API. On your own machine it is the **local service**: it
listens on `127.0.0.1:8770` (or a Unix socket), keeps packs memory-mapped and answers cached in RAM,
with no keys needed. Bound anywhere else it is the **web server**: API keys, rate limits, CORS and
coordinate-free logs. This page covers hosting it for other people.

## The API

| Request | Answer |
|---|---|
| `GET /v1/lookup?lat=43.6426&lon=-79.3871&worldview=IN,de_facto` | one `Result` |
| `POST /v1/lookup` `{"points": [[lat, lon], ...], "worldview": ["IN"]}`, and `"languages"`, `"near": false`, `"altitude_m"` (one number, or one per point) | `{"results": [Result, ...]}` |
| `POST /v1/lookup_area` `{"areas": [[south, west, north, east], ...]}` (or GeoJSON), up to 100 | `{"results": [AreaResult, ...]}` (docs/area-lookup.md) |
| `POST /v1/parse` `{"texts": ["Toronto, ON; Remote - US", ...], "context": ["US", "CA"]}` | `{"results": [{"remote", "work_modes", "remote_scope", "places", "unparsed"}, ...]}`, one per text (below) |
| `GET /v1/health` | `{"status", "data_version", "uptime_s"}` (and `cache` for the service) |
| `GET /v1/attribution` / `?format=json` | the attribution markdown / registry entries of the sources of the packs served (`&all=1`: every source) |
| `GET /v1/version` | `{"placewise", "api", "data_version", "max_batch", "worldview": {"order", "locked"}}` |

`POST /v1/parse` reads free-text locations (job listings, profiles) with
`placewise.text.parse_location`, confirming and placing cities with the server's own forward
search, so it needs the packs' name indexes. `texts` holds up to `server.max_batch` strings (each
at most 2,000 characters; `null` reads as empty); `context` is null or the country codes or names
the texts most likely refer to (an unknown one is a 400). Each result's `places` are the parts'
likeliest readings in the order written, each place once, keys left out when unknown:

```json
{"city": "Ulm", "admin1_code": "BW", "admin1_name": "Baden-Württemberg", "country": "DE",
 "id": "geonames:2820256", "confidence": 1.0}
```

`admin1_code` is the ISO 3166-2 code without the country (`ON`, `BW`, `ENG`), `metro` a region
such as `GTA`, `id` the city's placewise id when search confirmed it, and `"remote": true` marks a
place a remote listing is limited to (`Remote - US`). The result's own `remote` says whether any
part of the text is remote (remote, WFH, distributed, anywhere); `unparsed` lists the text read as
no place (`N/A`, site names). A batch costs one rate-limit token per 100 texts.
`placewise.Client.parse(texts, context=None)` sends it in batches.

A `Result` is exactly `Result.to_dict()`. When the operator locked the worldview, each response
also says `"worldview_locked": true` once (beside a single Result's fields, or beside `results`).
Errors are `{"error": {"code": ..., "message": ...}}`:

| Status | `code` | When |
|---|---|---|
| 400 | `bad_request` | lat/lon missing, not finite or out of range; bad JSON; unknown parameter |
| 401 | `unauthorized` | missing, invalid or revoked API key |
| 403 | `forbidden`, `worldview_locked` | browser origin not allowed; wrong Host on loopback; proxied request to a keyless server; a different worldview with `conflict = "reject"` |
| 404 / 405 | `not_found` / `method_not_allowed` | unknown path / wrong method (`Allow` lists the right ones) |
| 411 / 415 | `length_required` / `unsupported_media_type` | POST without Content-Length / not `application/json` |
| 413 | `batch_too_large` / `payload_too_large` | more than `server.max_batch` points or texts / body over 1 MiB |
| 429 | `rate_limited` | over the key's (or address's) rate; wait `Retry-After` seconds |
| 500 / 503 | `internal` / `busy` | a failure (details are never sent) / too many connections |

Clients in Python use `placewise.service.Client` (also `placewise.Client`), which has the same
`lookup` / `lookup_many` as the library's `Geocoder`, batches transparently and raises one exception
class per error:

```python
from placewise.service import Client
geo = Client("https://geo.example.org", key="pw_...")
geo.lookup(43.6426, -79.3871).label
```

## API keys

Keys are required on any non-loopback bind (`server.require_keys`, on by default).

```
placewise server keys add --label "photo app" --rate-limit 600   # prints the key once
placewise server keys list                                       # ids, labels, limits; never keys
placewise server keys revoke 3f9a1c2b                            # a running server notices at once
```

- A key is `pw_` plus 32 random bytes. It is printed once and never stored: the keys file holds
  its SHA-256 (with id, label, creation time and rate limit), and checks use
  `hmac.compare_digest` against every stored hash, so a stolen keys file grants nothing and timing
  reveals nothing.
- The file is `$PLACEWISE_KEYS_FILE`, else `~/.config/placewise/server-keys.json` (macOS:
  `~/Library/Application Support/placewise/`, Windows: `%APPDATA%\placewise\`). It is written
  atomically with mode 0600 in a 0700 directory. Pass `--keys-file` to `serve` and `keys` to use
  another one.
- Clients send `Authorization: Bearer <key>`. Only send keys over HTTPS. The Python client warns
  when a key would go over plain `http://` to another machine.
- `--rate-limit` is requests per minute, 0 for unlimited (default 600). Each key has a token
  bucket holding 10 seconds of its rate. A batch costs one token per 100 points, so one big batch is
  answered and later requests wait out the debt.

## TLS via a reverse proxy

placewise speaks plain HTTP. Put a TLS-terminating proxy in front of it, and bind placewise to
loopback with `--require-keys`. Requests then all arrive from 127.0.0.1, and a loopback bind
alone would not ask for keys.

As a safety net, a loopback server *without* keys refuses any request that carries
`X-Forwarded-For`, `Forwarded`, `X-Real-IP` or `X-Forwarded-Host` (403, "restart with
--require-keys"). If you forget the flag, the proxy fails closed instead of opening your instance
to the internet.

```
placewise serve --host 127.0.0.1 --port 8770 --require-keys
```

**Caddy** (certificates are automatic):

```
geo.example.org {
    reverse_proxy 127.0.0.1:8770
    request_body {
        max_size 1MB
    }
}
```

**nginx**:

```nginx
server {
    listen 443 ssl;
    http2 on;
    server_name geo.example.org;
    ssl_certificate     /etc/letsencrypt/live/geo.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/geo.example.org/privkey.pem;

    client_max_body_size 1m;
    access_log off;            # or a format without $request / $args: query strings hold coordinates

    location / {
        proxy_pass http://127.0.0.1:8770;
        proxy_set_header X-Forwarded-For $remote_addr;   # fine: keys are required
        proxy_read_timeout 60s;
    }
}
```

The proxy's own access log is the usual leak. The default nginx `combined` format logs
`$request`, whose query string holds `lat` and `lon`. Turn the log off or use a format with
`$uri` instead. The Python client always sends lookups as POST bodies, so coordinates never appear
in URLs.

nginx can also proxy to a Unix socket (`proxy_pass http://unix:/run/placewise/placewise.sock;`
with `placewise serve --socket /run/placewise/placewise.sock --require-keys`). The socket is
mode 0600, so run nginx's worker as the same user or put both in a group and adjust it.

## Run as non-root, with a read-only data directory

placewise never needs root. Ports above 1024 need no privileges, and the proxy owns 443. Install
packs once as an admin step, then give the service read-only access:

```
sudo useradd --system --home /var/lib/placewise --shell /usr/sbin/nologin placewise
sudo -u placewise placewise --data-dir /var/lib/placewise/data data install world
sudo -u placewise placewise server keys add --label "my app" --keys-file /etc/placewise/server-keys.json
```

A systemd unit (`/etc/systemd/system/placewise.service`):

```ini
[Unit]
Description=placewise geocoding server
After=network.target

[Service]
User=placewise
Group=placewise
ExecStart=/usr/local/bin/placewise --offline --data-dir /var/lib/placewise/data serve \
    --host 127.0.0.1 --port 8770 --require-keys --keys-file /etc/placewise/server-keys.json
Environment=PLACEWISE_CONFIG=/etc/placewise/placewise.toml
Restart=on-failure
# the data, config and keys are read-only; nothing is written at runtime
ReadOnlyPaths=/var/lib/placewise/data /etc/placewise
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
NoNewPrivileges=true
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
MemoryDenyWriteExecute=true

[Install]
WantedBy=multi-user.target
```

`--offline` means the server never downloads anything (the same as `[data] mode = "locked"`; auto
mode would fetch a country pack in the middle of a request the first time a point in that country
arrives, and even the default manual mode installs the world pack on first use, so a server should
always run locked: install the packs it serves first, `placewise data status` lists them with their
size on disk). Updating data is a deliberate step (`placewise data update`, then `systemctl restart
placewise`). On SIGTERM (`systemctl stop`) the server stops accepting connections, lets requests
already in progress finish (up to 10 s) and exits.

In a container, mount the data directory read-only (`-v /srv/placewise/data:/data:ro`), run as a
non-root UID, and use `--read-only` for the root filesystem.

## Configuration that matters for hosting

In `placewise.toml` (or `PLACEWISE_SERVER_*` variables):

```toml
[server]
host = "127.0.0.1"
port = 8770
require_keys = true        # turning this off on a public address is logged as a warning
log_coordinates = false    # coordinates reveal where people live; keep it off
max_batch = 10000
cors_origins = ["https://app.example.org"]   # browsers on other origins get 403; "*" only if you list it

[data]
mode = "locked"           # never download at runtime; install packs as an admin step

[worldview]
lock = true                # requests can't change the worldview; each response says worldview_locked once
conflict = "ignore"        # or "reject": a request for another worldview gets 403 worldview_locked
```

## Hosting a mirror

Packs are published as release assets of `amolvenkataraman/placewise-data`, and that stays the
official copy. Anyone can host another: a mirror is a static directory, its **base**, served by any
web server, object store or CDN that serves files as they are, or just a directory on disk. It
holds one directory per release, `<base>/<version>/`, and the newest `releases.json` at
`<base>/releases.json`:

```
placewise/
  releases.json
  2027.01/       index-v3.json  world-2027.01.pw  usa-2027.01.pw  SHA256SUMS ...
  2027.01.1/     index-v3.json  usa-2027.01.1.pw  SHA256SUMS ...
```

A release uploads only the packs that changed, and its index lists every other pack at its path in
the release that published it (`2027.01/world-2027.01.pw`), so a mirror of a release needs the
directories of the releases its index lists packs from; `releases.json` lists them all.

1. Download each release's files (`gh release download 2027.01 --repo amolvenkataraman/placewise-data
   --dir placewise/2027.01`, or the assets from the release page): `index-v3.json`, the `.pw` packs,
   `SHA256SUMS` and the rest. Releases up to 2026.11.1 have `index.json` and `.tar.xz` packs
   instead. Keep the names; check them with `sha256sum -c SHA256SUMS` in each directory. Copy the
   newest release's `releases.json` to the base.
2. Serve the base unchanged (`https://mirror.example.org/placewise/`) or leave it on disk
   (`/srv/placewise`). Supporting HTTP `Range` requests (any static file server does) lets range
   readers use the mirror too.
3. Point clients at it, ahead of the official host: `placewise data install world --mirror
   https://mirror.example.org/placewise/`, `data.mirrors = ["/srv/placewise"]` in
   `placewise.toml`, `PLACEWISE_DATA_MIRRORS=url1,url2`, or `Store(mirrors=[...])`. Rust
   applications pass them in `InstallOptions::extra_mirrors`, and can read local copies with
   `FileFetcher`.

A mirror given as one release's directory (`…/placewise/2027.01/`) stands for the base above it.
Every path is joined to the base and can't leave it: the store refuses a path with a scheme or
host, `..`, a backslash, a query or an empty segment, whatever an index says.

A client tries its own mirrors first, then the index's location for each pack, then the index's
`mirrors` ([docs/pack-format.md](pack-format.md#mirrors-and-the-order-copies-are-tried)). The
index is still read from the official URL when it can be, so a stale mirror can't hold anyone on
an old release; when the official host is unreachable it comes from the first mirror that has it.
Nothing about a mirror is trusted: every file is checked against the index's size and SHA-256, and
a missing, damaged or altered file is passed over for the next copy. For a machine with no access
to the official host at all, set `data.index_url` to the mirror as well.

### One address for a whole release

`index-v3.json` is a release's mirror list: each pack's path, size and SHA-256, and `mirrors`, the
places that have the files (GitHub's page for that release first). So one setting is enough,
`data.index_url` (`PLACEWISE_INDEX_URL`, `--index-url`, `Store(index_url=...)`), and it takes any
of:

| `data.index_url` | Where packs come from |
|---|---|
| `https://mirror.example.org/placewise/2027.01/` | the base above it, then the index's `mirrors` |
| `/srv/placewise/2027.01` or `file:///srv/placewise/2027.01/` | the same, from disk |
| `/etc/placewise/index-v3.json`, the file alone | no release's directory, so the index's `mirrors` |

Changing it takes effect at once: an index cached from another address isn't planned from, except
in locked mode, which downloads nothing. To list your own copies in an index, edit its `mirrors`:
a pack must still match its SHA-256, whoever sent it.

### Trying a release before it is out

A local release folder written as `<base>/<version>/` (`packbuild.release --out
/srv/placewise/2027.01.1`) is such an address when the releases it lists packs from are beside it:
point an app at it, or serve the base with any static file server. To try it from GitHub, publish
it with `--prerelease`: clients read `releases/latest`, which a prerelease never is, so only those
pointed at it see it:

```
PLACEWISE_INDEX_URL=https://github.com/amolvenkataraman/placewise-data/releases/download/2027.01/
```

`gh release edit 2027.01 --repo amolvenkataraman/placewise-data --prerelease=false --latest` then
makes the same files the latest release. A release built again under the same version replaces what
is installed on the next `placewise data update` (or `install`), which compares SHA-256s.
`packbuild.release --mirror 'https://cdn.example.org/placewise/{version}/'` adds a mirror to the
index.

## What the server does for you

- **Logs:** each request is logged as method, path (without the query string), status and
  duration. Coordinates, client addresses, request lines, unknown paths and exception messages are
  never logged unless `log_coordinates = true`. The standard library's own request logging is
  switched off.
- **Headers:** `X-Content-Type-Options: nosniff`, a `Content-Security-Policy` allowing nothing,
  `Referrer-Policy: no-referrer` and `Cache-Control: no-store` on lookups. There is no `Server`
  header with a version banner.
- **Input:** `lat` and `lon` must be finite and in range. Unknown or repeated parameters, strings
  in JSON, NaN/Infinity, deep nesting and chunked bodies are rejected. Bodies are limited to 1 MiB,
  checked against Content-Length before anything is read.
- **Connections:** at most 256 at once (the rest get an immediate 503). Each socket read times out
  after 30 s, so idle or slow clients can't hold threads.
- **Concurrency:** requests run in threads that share one Geocoder. Its indexes and caches are
  built on first use under a lock, once, and never seen half built, so concurrent requests get the
  answers lone ones get. (Python's GIL means threads add little throughput; run several processes
  behind the proxy for more.)
- **Loopback:** a server bound to loopback only answers requests addressed to `localhost`,
  `127.0.0.1` or `[::1]`, which blocks DNS rebinding from web pages. A Unix socket is created with
  mode 0600, so other local users can't connect.

## What it doesn't do

- No TLS of its own (use a proxy, above).
- It doesn't trust `X-Forwarded-For`. Per-address rate limiting sees the proxy's address, which is
  why keys (rate limited per key) are required behind one.
- It isn't a DDoS shield. Put connection and request-rate limits in the proxy for a public
  instance.
