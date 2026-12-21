"""The pack store: where packs come from, where they live on disk, and the limits on fetching them."""

# Hosting is not final (GitHub Releases, Codeberg or self-hosting are all still open). Whatever
# wins, a release is one directory holding index.json and the archives it names relatively, so
# moving it later only changes this line; users can already point elsewhere with
# PLACEWISE_INDEX_URL, data.index_url or data.mirrors.
# Pinned to data 2026.12.1 for the 0.3.0 release candidates: that data release is a prerelease
# itself, which releases/latest never serves. A final release reads releases/latest/download/
# (python -m placewise.tools.release refuses to release one that doesn't).
DEFAULT_INDEX_URL = (
    "https://github.com/amolvenkataraman/placewise-data/releases/download/2026.12.1/index.json"
)
# a data release's own files, whatever release is the latest
RELEASE_URL = "https://github.com/{repo}/releases/download/{tag}/"
INDEX_FILENAME = "index.json"  # appended to a mirror given as a directory
# schema-3 packs are listed beside index.json; read first, index.json when a release has none
INDEX_V3_FILENAME = "index-v3.json"
# every release with its schema and its index's path under the base (docs/pack-format.md,
# "releases.json"); read first at an address that isn't one release's (none up to data 2026.12.1)
RELEASES_FILENAME = "releases.json"
# GitHub serves the latest release's files at the first, and each release at the second + its tag
GITHUB_LATEST_DIR = "/releases/latest/download/"
GITHUB_RELEASES_DIR = "/releases/download/"
# how an installed schema-3 pack is kept (docs/pack-format.md, "The storage policy")
STORAGE_COMPRESSED, STORAGE_INFLATED = "compressed", "inflated"
STORAGE_FORMS = (STORAGE_COMPRESSED, STORAGE_INFLATED)

ENV_DATA_DIR = "PLACEWISE_DATA_DIR"
ENV_INDEX_URL = "PLACEWISE_INDEX_URL"

APP_DIR_NAME = "placewise"
DEFAULT_DATA_DIR = ".placewise"  # under the home directory, on every platform, unless configured
PACKS_DIR = "packs"
INDEX_CACHE = "index.json"
OVERRIDES_FILE = "overrides.toml"
LOCK_FILE = ".lock"

# Data modes (DataSettings.mode): how packs beyond the world pack arrive.
MODE_AUTO = "auto"  # fetched when a lookup or search needs them (kinds in data.auto_packs)
MODE_MANUAL = "manual"  # only `placewise data install`; the world pack still installs on first use
MODE_LOCKED = "locked"  # never download anything, not even the index (data.offline = true)
MODES = (MODE_AUTO, MODE_MANUAL, MODE_LOCKED)

# Pack kinds (index.json "kind", docs/pack-format.md): what a pack adds to the answers.
KIND_BASE = "base"  # the world pack: countries, admin1, cities, airports, time zones
KIND_COUNTRY = "country"  # one country in depth: municipality, county, metro area, postal code
KIND_PARKS = "parks"
KIND_WATER = "water"
KIND_NOTABLE = "notable"
KIND_POSTAL = "postal"  # postal areas split out of a country pack (it requires that pack)
KIND_TOWNS = "towns"  # town and city outlines where no country pack names places (world-towns)
KIND_NAMES = "names"  # schema 3: other packs' places in more languages (by languages, not a choice)
KIND_OTHER = "other"
PACK_KINDS = (
    KIND_BASE, KIND_COUNTRY, KIND_PARKS, KIND_WATER, KIND_NOTABLE, KIND_POSTAL, KIND_TOWNS, KIND_OTHER,
)  # fmt: skip
# data.auto_packs choices
AUTO_KINDS = (KIND_COUNTRY, KIND_PARKS, KIND_WATER, KIND_NOTABLE, KIND_POSTAL, KIND_TOWNS)
COVERS_WORLD = "*"  # a pack's `covers` for world-wide data
# What a search's kinds= asks of the packs (PlaceKind value -> pack kind): a search for parks in
# Canada fetches can-parks in auto mode even when parks aren't in data.auto_packs.
SEARCH_KIND_PACKS = {
    "admin2": KIND_COUNTRY,
    "admin3": KIND_COUNTRY,
    "locality": KIND_COUNTRY,
    "sublocality": KIND_COUNTRY,
    "borough": KIND_COUNTRY,
    "region": KIND_COUNTRY,
    "postal_code": KIND_POSTAL,
    "park": KIND_PARKS,
    "water": KIND_WATER,
    "university": KIND_NOTABLE,
    "building": KIND_NOTABLE,
    "station": KIND_NOTABLE,
    "landmark": KIND_NOTABLE,
    "beach": KIND_NOTABLE,
    "viewpoint": KIND_NOTABLE,
}
# Auto mode plans from the cached index while it is this fresh, so a lookup only touches the
# network when a pack is actually missing.
INDEX_PLAN_MAX_AGE_S = 7 * 24 * 3600
# Auto mode keeps its choice of packs while the packs folder's modification time stays the same.
# A time this recent isn't relied on: filesystems count it in steps of up to 2 s (FAT), so another
# change could leave it as it is.
PACKS_SETTLED_S = 2.0

# The index and pack schemas the store reads, the archive limits (unpacked size, entries) and the
# hashing are placewise-store's: crates/placewise-store/src/consts.rs.
PACK_SCHEMA = 2  # pack.json / pack layout this code writes (docs/pack-format.md)
PACK_SCHEMA_V3 = 3  # one `.pw` file per pack, listed in index-v3.json
PACK_MANIFEST = "pack.json"
PACK_FILE_SUFFIX = ".pw"  # a schema-3 pack: one file, `<name>-<version>.pw` (docs/pack-format.md)

# Pack names become directory names, so they are restricted to what's safe on every platform.
PACK_NAME_PATTERN = r"[a-z0-9][a-z0-9-]*"
PACK_VERSION_PATTERN = r"\d{4}\.\d{2}(?:\.\d+)?"  # CalVer YYYY.MM with an optional .N re-release

# Generic on purpose: identifies the software, never the person or machine running it.
USER_AGENT = "placewise/{version}"
URL_SCHEMES = ("https", "http", "file")  # file:// for local builds; archive hashes guard plain http
HTTP_TIMEOUT_S = 30.0  # per socket operation, not the whole download

INDEX_MAX_BYTES = 4 * 1024 * 1024  # an index is a few hundred bytes per pack
# Downloads stop at the index's size plus this slack, so a broken or hostile server can't fill the
# disk before the hash check gets to fail; the hash is the real check, so a little leeway is free.
# The fetcher refuses a Content-Length past it; placewise-store stops reading there (same value).
DOWNLOAD_SLACK_BYTES = 64 * 1024

# Lock: a holder refreshes the lock file's mtime while it works, so a lock untouched for this long
# belongs to a process that died, and the next one may take it over.
LOCK_STALE_S = 300.0
LOCK_HEARTBEAT_S = 10.0
LOCK_WAIT_S = 600.0  # how long to wait for another process's install before giving up
LOCK_POLL_S = 0.05
