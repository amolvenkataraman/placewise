# Benchmarks

What placewise measures at, and how to measure it again. The budgets each use case is held to, and
how they are checked, are in [use-cases.md](use-cases.md).

Unless a section says otherwise: data release 2026.11.1 with all 14 location packs, on an AMD Ryzen
7 7800X3D (8 cores, 16 threads), a desktop shared with other jobs at a load of 6 to 13. Expect a
quiet machine to do a little better, and run the commands on your own packs to compare.

## Speed and memory

Measured on 2026-12-17 with `benchmarks/budgets.py`. "Compressed" is a pack as published, the
default; "inflated" is the larger form that processes share ([the storage
policy](pack-format.md#the-storage-policy)). The last column is 0.1.0a2, the previous release on
PyPI, on the same data.

| | Budget | Inflated | Compressed | 0.1.0a2 |
|---|---|---|---|---|
| **Bulk** (UC1): points per CPU-second per core, every field | ≥ 25,000 | 32,900 | 31,700 | 22,000 |
| the same with `near=False` | ≥ 35,000 | 46,700 | 45,100 | 26,400 |
| scaling over 4 processes, 1 is linear | ≥ 0.8 | 0.99 | 0.99 | 0.91 |
| own memory of one process | ≤ 1 GB | 230 MB | 866 MB | 2,818 MB |
| memory of 4 processes together (PSS) | ≤ 2 GB | 1.57 GB | **3.62 GB** | 7.8 GB |
| **Service** (UC3): cold start to the first answer | ≤ 1 s | 0.57 s | **1.24 s** | 1.40–1.42 s |
| one lookup, p50 / p99 | ≤ 2 / 20 ms | 0.53 / 0.94 ms | 0.53 / 1.37 ms | 5.3–5.4 / 8.9–9.8 ms |
| resident memory | ≤ 1 GB | 361 MB | 447 MB | 1,817 MB |
| **Phone** (UC2): the bundled `world-admin` pack | ≤ 8 MB | | 7.29 MB | |
| `world-admin` + `can`, resident | ≤ 100 MB | | 84–91 MB | 781 MB, with `world` |
| first lookup | ≤ 150 ms | | 59–71 ms | 250 ms |
| disk for both packs | ≤ 150 MB | | 52 MB | 141 MB |

Bold numbers miss their budget. Both are compressed packs where every process decodes its own copy,
so a server or a bulk job should keep its packs inflated (`storage = "inflated"`).

With every pack open, most of a lookup's time goes to `near`: distances to the nearest park, lake,
landmark and postcode outline. `near=False` skips them.

```sh
uv run python benchmarks/bench.py --packs ~/.placewise/packs      # cold start, lookups, batches, search
uv run python benchmarks/budgets.py uc1 --packs DIR --processes 1,4 --points 20000
uv run python benchmarks/budgets.py uc3 --packs DIR
uv run python benchmarks/budgets.py uc2 --packs world-admin-V.pw can-V.pw --cap 100M
```

## Browser

Measured in headless Chromium, in the [Sandbox](sandbox.md) over `world-admin`, read by HTTP ranges
from a local server. Measured on 2026-12-20 over data 2026.12's dry run, three
times on a busy machine (load 15 on 16 cores).

| | Budget (UC4) | Measured |
|---|---|---|
| wasm module | ≤ 1.5 MB gzip | 780 KB gzip, 2.39 MB raw |
| first lookup, once the map is up | ≤ 300 ms | 119 and 245 ms, and **1.3 s** in the first run; 438–643 ms at a load of 40–46 |
| data before the first paint | ≤ 10 MB | 8.2 MB: 3.1 MB of the pack, the rest the page, the map library and the module |
| memory of the tab | ≤ 250 MB | **252–297 MB**, the map included; about 350 MB with `world` and `world-water` |

The tab misses its budget since the map fills the window and draws twice the tiles.

Over a whole release, on a tour of ten cities with a lookup in each (two runs; PSS and swap):

| | Before worker replacement and tile limits | Now |
|---|---|---|
| the tab at rest after the tenth city | 885–891 MB | **297–344 MB** |
| its highest moment, making New York's tiles | 1,033–1,049 MB | 811–825 MB |
| the browser's GPU process after the tour | 453–492 MB | 155–181 MB |

It ends at 356 MB at twice the pixel density and 397 MB in a 2560×1440 window.

With all 14 packs read by range, the first lookup takes about 14 s in Node, because it builds every
layer's indexes.

`pnpm build:wasm` in `web/core` prints the module's size. For the rest, run `placewise sandbox
--port 8779 --packs world-admin-V.pw`, then `pnpm uc4` in `web/sandbox`. For the tour, serve a
whole release and run `pnpm memory`.

## Search

`tests/e2e/test_e2e_search_quality.py` asks 364 queries and prints how often the right place comes
first: big and small cities, ambiguous names, states, districts, parks, waters, landmarks, airport
and postal codes, typos, prefixes and former names, mostly in the US, Canada and India. On the
2026.11 packs the right place came first for **99.7%** and in the first three for **100%**. The one
miss is Manali, where the suburb of Chennai outranks the hill town.

Over the same queries, `find` takes 0.7 ms (p95 3.2 ms) and `suggest`, with half of each query
typed, 1.4 ms (p95 4.6 ms), on one thread.

## Pack sizes

The 2026.11.1 packs before and after their conversion to [schema 3](pack-format.md), without
prebuilt indexes, zstd level 19:

| Pack | schema-2 directory | `.tar.xz` | `.pw` | inflated | `head_bytes` |
|---|---|---|---|---|---|
| world | 49.7 MB | 14.3 MB | 21.2 MB | 49.7 MB | 174 KB |
| can | 91.3 MB | 23.3 MB | 43.6 MB | 91.7 MB | 69 KB |
| ind | 70.3 MB | 17.9 MB | 31.5 MB | 75.6 MB | 114 KB |
| usa | 71.6 MB | 29.2 MB | 36.4 MB | 71.4 MB | 86 KB |
| usa-zip | 54.4 MB | 25.8 MB | 28.2 MB | 54.2 MB | 42 KB |
| world-postal | 58.7 MB | 9.8 MB | 24.7 MB | 76.8 MB | 247 KB |
| all fourteen | 672.5 MB | 238.1 MB | **307.7 MB** | 696.7 MB | 1.1 MB |

### Prebuilt indexes

[Prebuilt indexes](pack-format.md#prebuilt-indexes) add 43.7 MB to the fourteen packs, 12.9%: k-d
trees 23.0 MB, border trees 20.7 MB. `world-postal` grows most (56%), then `world-towns` (54%) and
`usa-parks-local` (39%). In return the cold start takes half the time compressed and 0.42 of it
inflated. The [per-feature indexes](pack-format.md#per-feature-indexes) the store adds when it
inflates a pack take the inflated set from 847 MB to 1,480 MB, and cut a process's own memory after
a bulk batch from 846 MB to 230 MB.

### Names packs read by range

Storing [each entry's row](pack-format.md#the-targets-row-in-the-names-pack) adds 16.0 MB to the 217
names packs of 2026.11.1 (220.9 to 237.0 MB). With all 231 packs read by range, the bytes fetched
before the first answer of `find("Mailand")` fall from 270.4 to 213.2 MB.

## Reading one pack by range

`world.pw` over HTTP Range from a local server, 300 lookups near cities, each the country and admin1
containing the point and the nearest city:

| | Requests | Data |
|---|---|---|
| Opening | 1 | 176 KB |
| A lookup by a fresh reader, opening included (mean / p95) | 17 / 22 | 452 / 647 KB |
| A lookup once warm (mean / p95) | 1.07 / 5 | 32 / 145 KB |

Fetching the index sections at open (577 KB for `world`) makes a first lookup 9 requests and 977 KB.
Reproduce with `benchmarks/range_read.py`.

## world-admin

`world-admin` of 2026.11.1 is 7.29 MB, its outlines simplified to 25 m. Over 1,214,981 golden
lookups it answers as `world` does for all but 10,119, and each of those lies within the 39.9 m its
manifest promises of an outline, or at sea between two countries. Of a million points spread evenly
over the globe, 10 differ.

`python -m packbuild.world_admin <world pack> --out DIR --check` measures it.

## Area lookups

How often each field of `lookup_area` is uniform, over 12 packs (world, usa, usa-zip, can, ind,
world-parks, usa-parks, can-parks, world-postal, world-towns, world-water, world-notable). Each row
is 25 areas centred on random land points; a polygon has 3 to 9 vertices and sometimes a hole. Each
cell counts the areas whose field was uniform, and a field empty everywhere counts as uniform. `ms`
is the mean time per area on one core; the first row includes building the packs' indexes. Every
area was also checked at 1,000 random points inside it, and none disagreed.

Locality and regions follow city, and borough follows admin1.

**World**, land points between 60° S and 75° N:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 24 | 22 | 22 | 22 | 22 | 21 | 22 | 25 | 22 | 24 | 19 | 30 |
| polygon 0.01° | 24 | 24 | 24 | 24 | 24 | 22 | 24 | 25 | 24 | 25 | 21 | 2 |
| box 0.1° | 24 | 20 | 20 | 16 | 20 | 13 | 20 | 25 | 21 | 24 | 11 | 2 |
| polygon 0.1° | 24 | 21 | 21 | 17 | 20 | 17 | 21 | 25 | 22 | 24 | 12 | 11 |
| box 1° | 16 | 9 | 9 | 3 | 9 | 3 | 9 | 16 | 6 | 23 | 2 | 17 |
| polygon 1° | 21 | 12 | 12 | 7 | 12 | 8 | 12 | 22 | 10 | 23 | 3 | 19 |

**United States**, land points in 25–49° N, 125–67° W, where the US packs' counties, ZCTAs and
names apply:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 25 | 25 | 20 | 20 | 19 | 24 | 24 | 25 | 22 | 11 | 22 |
| polygon 0.01° | 25 | 25 | 25 | 20 | 20 | 20 | 24 | 24 | 25 | 22 | 13 | 2 |
| box 0.1° | 25 | 17 | 17 | 3 | 4 | 2 | 16 | 23 | 22 | 13 | 2 | 3 |
| polygon 0.1° | 25 | 21 | 21 | 6 | 7 | 6 | 20 | 23 | 23 | 20 | 3 | 3 |
| box 1° | 21 | 1 | 1 | 0 | 1 | 0 | 1 | 10 | 8 | 3 | 0 | 40 |
| polygon 1° | 23 | 1 | 1 | 0 | 1 | 0 | 1 | 15 | 12 | 4 | 0 | 35 |

**Canada**, land points in 43–55° N, 125–60° W (some in the US):

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 24 | 24 | 22 | 22 | 21 | 24 | 25 | 24 | 21 | 10 | 23 |
| polygon 0.01° | 25 | 24 | 24 | 23 | 23 | 23 | 24 | 25 | 24 | 22 | 11 | 3 |
| box 0.1° | 24 | 15 | 15 | 9 | 9 | 11 | 15 | 24 | 14 | 14 | 3 | 3 |
| polygon 0.1° | 25 | 19 | 19 | 15 | 14 | 15 | 19 | 24 | 20 | 16 | 6 | 10 |
| box 1° | 18 | 2 | 2 | 2 | 2 | 2 | 2 | 14 | 1 | 5 | 0 | 16 |
| polygon 1° | 20 | 4 | 4 | 4 | 4 | 4 | 4 | 17 | 6 | 10 | 0 | 12 |

**India**, land points in 9–30° N, 72–86° E:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 17 | 17 | 16 | 16 | 17 | 17 | 25 | 25 | 25 | 13 | 29 |
| polygon 0.01° | 25 | 22 | 22 | 21 | 21 | 22 | 22 | 25 | 25 | 25 | 19 | 2 |
| box 0.1° | 23 | 1 | 1 | 0 | 1 | 1 | 1 | 23 | 18 | 25 | 0 | 2 |
| polygon 0.1° | 24 | 8 | 8 | 4 | 6 | 8 | 8 | 25 | 22 | 25 | 2 | 2 |
| box 1° | 18 | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 3 | 25 | 0 | 15 |
| polygon 1° | 21 | 0 | 0 | 0 | 0 | 0 | 0 | 18 | 9 | 25 | 0 | 27 |

Random land is mostly countryside. In dense cities named points and parks are all around. These are
50 areas each, of about 100 m and 1 km:

**Toronto**, 43.6–43.83° N, 79.6–79.15° W:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.001° | 50 | 49 | 49 | 49 | 43 | 45 | 49 | 50 | 50 | 49 | 21 | 14 |
| polygon 0.001° | 50 | 49 | 49 | 49 | 47 | 47 | 49 | 50 | 50 | 50 | 25 | 4 |
| box 0.01° | 50 | 40 | 40 | 40 | 4 | 11 | 40 | 46 | 44 | 41 | 2 | 4 |
| polygon 0.01° | 50 | 43 | 43 | 43 | 16 | 21 | 43 | 48 | 46 | 46 | 5 | 5 |

**Delhi**, 28.45–28.8° N, 77–77.35° E:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.001° | 50 | 44 | 44 | 36 | 34 | 44 | 44 | 49 | 50 | 50 | 13 | 18 |
| polygon 0.001° | 50 | 47 | 47 | 39 | 38 | 47 | 47 | 49 | 50 | 50 | 15 | 3 |
| box 0.01° | 50 | 15 | 15 | 8 | 4 | 15 | 15 | 48 | 44 | 50 | 0 | 4 |
| polygon 0.01° | 50 | 25 | 25 | 17 | 9 | 25 | 25 | 48 | 47 | 50 | 0 | 5 |

**New York**, 40.6–40.85° N, 74.02–73.8° W (14 to 19 of the 50 cross a shore):

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.001° | 36 | 36 | 36 | 33 | 27 | 33 | 36 | 49 | 36 | 50 | 2 | 17 |
| polygon 0.001° | 36 | 36 | 36 | 35 | 32 | 35 | 36 | 50 | 36 | 50 | 2 | 4 |
| box 0.01° | 31 | 27 | 27 | 6 | 1 | 6 | 27 | 40 | 31 | 42 | 0 | 5 |
| polygon 0.01° | 33 | 31 | 31 | 14 | 8 | 14 | 31 | 46 | 33 | 47 | 0 | 8 |

- Large areas cost more, because the proofs bound many candidates' distances: 1° areas take 12 to
  40 ms.
- In the US, admin1 is rarely uniform over 1° areas. The state comes from the county boundaries, and
  a 1° area almost always crosses a county line.
- What keeps `near` from being uniform is water within reach and notable places, whose reach is only
  0.3 to 2 km.

```sh
uv run python tests/engine/area_rates.py PACK...                                     # world
uv run python tests/engine/area_rates.py PACK... --seed 12 --within 25,-125,49,-67   # United States
uv run python tests/engine/area_rates.py PACK... --seed 13 --within 43,-125,55,-60   # Canada
uv run python tests/engine/area_rates.py PACK... --seed 14 --within 9,72,30,86       # India
# Toronto; Delhi: 28.45,77.0,28.8,77.35; New York: 40.6,-74.02,40.85,-73.8
uv run python tests/engine/area_rates.py PACK... --seed 15 --areas 50 --sizes 0.001,0.01 --within 43.6,-79.6,43.83,-79.15
```
