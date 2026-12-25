# Data packs

Everything placewise knows about places comes in **packs**: files it downloads once and reads from
disk. This page covers getting them, keeping them current, and using them offline. How updates,
releases and support are to work from 0.3.0 is in [decisions-0.3.md](decisions-0.3.md#data-releases-and-updates).

## Getting packs

The **world** pack installs by itself on first use. The rest is up to the mode:

| Mode | What it does |
|---|---|
| `manual` (default) | Only `placewise data install` adds packs. A lookup that a missing pack would improve says so once, in the log |
| `auto` | Fetches the packs a lookup or search needs, once, before it runs |
| `locked` | Never downloads anything, not even the index. A missing world pack is an error. Use it on servers |

```
placewise data status                 # mode, installed packs, size on disk
placewise data mode auto              # or manual, locked; written to placewise.toml
placewise data install usa usa-zip    # by name, with any pack they require
placewise data list                   # installed and available packs
placewise data update                 # newer versions; never automatic, never deletes
placewise data prune                  # delete old versions
placewise data remove usa-zip
```

You can also say what you need and let placewise choose the packs. `plan` shows them with their
sizes, and `install` takes the same options:

```
placewise data plan --regions FR,DE --languages fr,de --kinds base,country,postal
placewise data install --regions FR,DE --languages fr,de --kinds base,country,postal
```

### Auto mode

Auto mode fetches only the kinds in `data.auto_packs`, by default `country`: the packs that change
the city, county, metro area or postal code. Add others with `placewise data mode auto --kinds
country,parks,water`, or `PLACEWISE_DATA_AUTO_PACKS=country,parks`. The kinds are `country`,
`parks`, `water`, `notable`, `postal` and `towns`.

- A lookup in Japan fetches `jpn`, and `jpn-postal` if you asked for `postal`.
- Asking for a language (`languages=["ja"]`, or `names.languages`) fetches its names packs.
- A search for a kind (`find("Banff", kinds="park", country="CA")`) fetches that kind for its
  country, whatever `auto_packs` says.
- Packs always come from the release you have. When a newer one is out, auto mode fetches nothing
  more until you run `placewise data update`.

Fetching a pack tells the download host which country you looked up. Choose `manual` or `locked` if
that matters to you.

## Which packs there are

Data 2026.12.1, size to download. `placewise data list` shows the current ones.

| Pack | Size | What it adds |
|---|---|---|
| `world` | 38 MB | countries, states, 172,000 cities, airports, time zones, worldviews, search. Always needed |
| `usa` | 41 MB | counties, places, metro areas, ZIP postal cities |
| `can` | 45 MB | divisions, municipalities, metro areas, first three characters of the postal code, named places |
| `ind` | 33 MB | states, districts, PIN areas, post offices |
| other countries: `jpn`, `twn`, `bra`, or by region: `western-europe`, `asia`, `eastern-africa`, ... | 2 to 7 MB each | counties or districts, for about 170 countries |
| `usa-zip` | 30 MB | US ZIP Code areas. Without it US points have no postal code |
| postcodes: `jpn-postal`, `western-europe-postal`, ... and `world-postal` for the rest | 2 to 7 MB each | postcode points in about 120 countries ([postal.md](postal.md)) |
| `usa-parks`, `can-parks` | 31 and 9 MB | outlines of national, state and provincial parks ([parks.md](parks.md)) |
| `usa-parks-local` | 26 MB | city and county parks |
| `world-parks` | 1 MB | national parks and reserves elsewhere, as points |
| `world-water` | 28 MB | seas, rivers, lakes of 10 km² and more, reservoirs ([water.md](water.md)) |
| `world-notable` | 36 MB | 177,000 landmarks, stations, universities, stadiums |
| `world-towns` | 6 MB | town outlines outside the US, Canada and India |
| names packs: `world-names-de`, `usa-names-es`, ... | mostly under 1 MB each | names in other languages ([naming.md](naming.md#names-in-local-languages)) |
| `world-admin` | 8 MB | countries and states only, to bundle in an app ([pack-format.md](pack-format.md#world-admin)); in Rust, the [`placewise-world-admin`](rust-api.md) crate |

**European park outlines** (`eur-parks`) are in data 2026.11.1 and not in 2026.12 or 2026.12.1: the European
Environment Agency's service was down when they were built.

**Share-alike packs** hold OpenStreetMap data under the ODbL and fill gaps no other source covers:
China's counties, India's newer districts. They are off until you run `placewise data share-alike
on` (`data.share_alike`). Read [share-alike.md](share-alike.md) before you publish anything built on
them.

## Storage

Packs live in `~/.placewise/`. Change it with `--data-dir`, `PLACEWISE_DATA_DIR` or `data.data_dir`;
`placewise data where` prints it.

`data.storage` is how an installed pack is kept:

- `compressed` (default): as downloaded. The smallest on disk.
- `inflated`: about four times the disk. Processes share its memory and start faster, so use it for
  a server or a bulk job over many packs ([benchmarks.md](benchmarks.md#speed-and-memory)).

`data.storage_packs = ["world:inflated"]` sets it for one pack.

## Where packs come from

Packs are published as releases of
[placewise-data](https://github.com/amolvenkataraman/placewise-data/releases), and placewise reads
the latest one's index. The release candidates of 0.3.0 read data 2026.12.1 at its own address,
since it is a prerelease too. Every download is checked against the SHA-256 in that index, whichever host
sent it.

- **Another address**: `data.index_url` (`PLACEWISE_INDEX_URL`, `--index-url`) takes one release's
  URL, a local directory, or an `index-v3.json`. Use it to pin a release or to work without GitHub.
  A mirror's base, the directory above its releases, follows its newest release through
  `releases.json` ([pack-format.md](pack-format.md#releasesjson)).
- **Mirrors**: `data.mirrors` (`PLACEWISE_DATA_MIRRORS`, `--mirror`) lists copies to try first.
  [Hosting a mirror](self-hosting.md#hosting-a-mirror) shows how to make one.
- **Provenance**: `placewise data verify` re-checks installed packs. With `--provenance`
  (`pip install 'placewise[provenance]'`, or the GitHub CLI) it also checks the release's signed
  manifest: which code and inputs built it ([determinism.md](determinism.md#attestations)).

placewise 0.1.x stays on data 2026.11.1. It reads `index.json`, which every later release carries
unchanged, pointing there. Newer packs need placewise 0.3.

## Credits

```
placewise attribution                 # sources, licences and credit lines of your packs (--all, --short)
```

An app that shows placewise's data should show those credits, or link to
[ATTRIBUTION.md](../ATTRIBUTION.md), which lists every source.

## Settings

Settings are read in this order, later ones winning:

1. the shipped defaults;
2. `placewise.toml`: `$PLACEWISE_CONFIG`, else `./placewise.toml`, else the user's config folder;
3. environment variables, `PLACEWISE_<SECTION>_<KEY>`: `PLACEWISE_NEAR_AIRPORT=5`;
4. arguments: `placewise.load_settings(near_airport=5)`.

```toml
[data]
mode = "auto"
auto_packs = ["country", "postal"]

[names]
languages = ["en"]
```

placewise refuses a `PLACEWISE_*` variable it doesn't know, so a typo never silently does nothing.
Give your own app's variables another prefix. Beside the settings it takes `PLACEWISE_CONFIG`,
`PLACEWISE_INDEX_URL`, `PLACEWISE_DATA_DIR`, `PLACEWISE_KEYS_FILE` (a server's API keys), and
`PLACEWISE_DECISIONS` and `PLACEWISE_COVERAGE` (the Sandbox's files).
