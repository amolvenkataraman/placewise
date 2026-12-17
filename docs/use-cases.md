# Use cases and budgets

placewise is optimized for four use cases. Each one meets different limits: CPU, memory, disk,
network, binary size. Each therefore has its own budgets. They are starting targets for 0.3.0
(epic #19). CI enforces them once the Rust core lands (#11). They are refined once against
measurements, then frozen for the release. The README's "By the numbers" reports what is measured.

A change that helps one use case must not break another's budget. When two pull in different
directions (for example, a larger prebuilt index that speeds up bulk batches but grows a phone
install), the pack planner puts the optional data in a separate pack, rather than picking one use
case over the other.

Baseline (0.1.0a2, data 2026.11.1, one thread, `benchmarks/bench.py`):

- world pack alone: first lookup in 0.25 s, about 15,000 points/s, 370 MB peak;
- all 14 packs: first lookup in 6.1 s, 1,400 to 4,100 points/s, 2 GB RSS at the first lookup and
  up to 6 GB during 100k-point batches.

## UC1: Bulk offline geocoding on many CPUs

A server or workstation names millions to billions of points: logs, tracks, research datasets.
Every pack is installed, and memory and disk are plentiful. What matters is throughput per core
and scaling across cores.

| Budget | Target |
|---|---|
| Scaling across cores | ≥ 0.8 × linear up to the machine's physical cores |
| Throughput, all fields | ≥ 50,000 points/s per core |
| Throughput, `near=False` | ≥ 500,000 points/s per core |
| Memory | packs memory-mapped and shared across processes; a batch of any size streams in ≤ 2 GB |

Technical challenges:

- cache-friendly batch order (space-filling curve);
- no per-process copies of pack data;
- distance work (`near`) that costs nothing for callers who don't ask for it.

## UC2: Mobile, offline or semi-offline

A phone app has a small world pack bundled. It downloads a country pack and the name packs it
needs, when it needs them and through its own networking. It may read packs by byte range instead
of installing them whole. Memory, disk, first-lookup latency and battery are all limited.

| Budget | Target |
|---|---|
| Bundled `world-admin` pack (#16) | ≤ 8 MB compressed |
| Resident memory, `world-admin` + one country pack | ≤ 100 MB |
| First lookup after opening | ≤ 150 ms |
| A regional install (country + its names) | ≤ 150 MB on disk |

CI measures these on GitHub's arm64 Linux runner (`uc2-arm64`): `benchmarks/uc2-cgroup.sh` runs
`benchmarks/budgets.py uc2 --enforce` in a systemd scope capped at 100 MB of memory with no swap
and two CPUs, so a process that outgrows the cap is killed and the job fails.

**On a device.** The same measurement on a phone (Termux on Android, or any arm64 Linux board),
without CI's cgroup:

1. Install Python and `placewise` (`pip install --pre placewise`), and copy
   `world-admin-<version>.pw` and one country pack's `.pw` to the device (the `budgets` CI job
   uploads both as the `uc2-packs` artifact; `python -m packbuild.world_admin` builds world-admin).
2. Reboot, or drop the page cache (`echo 3 > /proc/sys/vm/drop_caches` as root) for a cold read.
3. Run `python benchmarks/budgets.py uc2 --packs world-admin-<version>.pw <country>-<version>.pw`.
   The JSON line gives each budget's number, and stderr says pass or fail. Where cgroups are
   available (`systemd-run --user --scope -p MemoryMax=100M -p MemorySwapMax=0 -p CPUQuota=200%`
   in front of the command), the cap is the CI job's.

The engine on the device is the same compiled core as on a desktop, so answers are the same
(#13). Only the numbers differ, and those are what the budgets check.

Technical challenges:

- prebuilt indexes, so nothing is built at runtime;
- lazy layers and touched-pages-only reads;
- range-readable packs;
- no network code in the core (the app supplies a fetcher, #8);
- the same answers as a desktop (#13).

## UC3: Self-hosted HTTP service

`placewise serve` answers many clients. Each request may ask for its own worldview and languages.
The service must start fast, keep tail latency low, and hold memory steady under load.

| Budget | Target |
|---|---|
| Cold start to first answer | ≤ 1 s |
| Single lookup, all packs | p50 ≤ 2 ms, p99 ≤ 20 ms |
| Per-request worldview and languages | no extra memory per view or language |
| Resident memory, all packs | ≤ 1 GB |

Technical challenges:

- worldview and language resolution as cheap per-request indirection, never per-view copies of
  the data;
- bounded batch memory;
- operator locks and per-region language overrides.

## UC4: Browser and wasm

A web page runs lookups locally through the npm package `placewise` (the wasm build, #17;
docs/wasm.md, with the budgets as measured). The Sandbox is
built on it. Download size and tab memory are what limit it, and packs are read over HTTP range
requests.

| Budget | Target |
|---|---|
| wasm binary | ≤ 1.5 MB gzip |
| First lookup after page load | ≤ 300 ms |
| Tab memory | ≤ 250 MB |
| Data fetched before the Sandbox's first paint | ≤ 10 MB |
| `world-admin`, when an app bundles it | ≤ 8 MB compressed (UC2's) |

Technical challenges:

- no threads, filesystem or C dependencies on the wasm path;
- in-memory and range-read pack access;
- switching worldview and language without refetching geometry.

## Where the budgets stand

Measured 2026-12-16 with `benchmarks/budgets.py` on data 2026.11.1: all 14 location packs with
their prebuilt indexes (docs/pack-format.md, "Prebuilt indexes", #32), against the same packs
without them, in both storage modes (docs/pack-format.md, "The storage policy"). The reference
machine is a shared x86-64 desktop (16 cores) that other jobs kept at a load of 35 to 50, so the
timings are the best of interleaved runs, and the ratio between the two sets is what carries to
another machine. "Before" is 2026-12-15, without prebuilt indexes, on the same machine under a
lighter load.

| Use case | Budget | Before: compressed / inflated | Now: compressed / inflated | |
|---|---|---|---|---|
| UC1, all 14 packs | scaling across 4 processes ≥ 0.8× | 0.98 / 1.02 | 0.87 / 0.62, at a load of 40 | not measurable here |
| | ≥ 50,000 pts/s per core, every field | 5,700 / 9,000 | 15,000 / 14,800 per CPU second, warm | **fail**, 3.3× short |
| | ≥ 500,000 pts/s per core, `near=False` | 7,300 / 12,800 | 16,500 / 17,600 per CPU second, warm | **fail**, 30× short |
| | ≤ 2 GB resident (4 processes, PSS) | 5.7 / 4.9 GB | 6.03 / 5.02 GB (6.11 / 5.16 without, same run) | **fail** |
| UC2, world-admin + `can` | world-admin ≤ 8 MB (5 MB before #16's curve) | 4.76 MB | 7.29 MB at 25 m (was 400 m; 0 faults outside 40 m of a border, #16) | pass |
| | resident ≤ 100 MB | 89 MB x86; 94 MB arm64 (CI) | 91 MB x86 | pass |
| | first lookup ≤ 150 ms | 66–71 ms x86; 91 ms arm64 (CI) | 133 ms x86 at a load of 40 | pass |
| | regional install ≤ 150 MB | 48 MB | 49 MB | pass |
| UC3, all 14 packs | cold start ≤ 1 s | 2.9 / 1.8 s | 2.52 / 1.12 s at a load of 35–50, where the packs without took 5.05 / 2.68 s: 0.50× / 0.42×, so about 1.45 / 0.75 s at the load of "before" | **fail** compressed, pass inflated |
| | p50 ≤ 2 ms, p99 ≤ 20 ms | 0.47 / 1.3 ms; 0.49 / 1.0 ms | 0.98 / 7.8 ms; 0.92 / 6.7 ms, under load | pass |
| | resident ≤ 1 GB | 619 / 667 MB | 621 / 557 MB (700 / 711 without) | pass |
| UC4, Sandbox over world-admin, Chromium | first lookup ≤ 300 ms | 55–88 ms | 94–125 ms from the click, the map drawn from engine tiles (engine 13–22 ms; 150–330 ms at a load of 30–44) | pass |
| | first-paint data ≤ 10 MB | 0.57 MB of pack; 7.2 MB in all | 1.8 MB of pack; 5.9 MB in all, tiles included | pass |
| | tab ≤ 250 MB | 114–118 MB engine; 360–390 MB with the interim map | 207–209 MB, the map included (docs/sandbox.md) | pass |

UC1's "before" throughput was measured right after a 1,000-point warm-up, so it still paid for
building trees; "now" is CPU time over 20,000 points once warm, the measure the load leaves
usable (`budgets.py`'s wall-clock figures at a load of 40 were 1,500 to 4,400 points/s).

- **What the prebuilt indexes did.** Every k-d tree over a point layer, and every polygon layer's
  tree of its features' borders, is now in the pack, read in place from the map: no process builds
  one, and N processes share one copy. The answers are the same byte for byte (golden diff over
  1,326,079 queries: 0 differences). The cold start takes half the time compressed and 0.42 of it
  inflated. They add 43.7 MB (12.9%) to the 14 packs.
- **UC3's cold start, compressed: about 0.45 s over budget.** What remains: decoding whole column
  and string sections from zstd (40% of it), the parks' names folded in Python at the first lookup
  (20%), and the postcode and notable-place layers set up. Inflated packs meet the budget now
  (`storage = "inflated"`, the storage policy's choice for a service). For compressed, the next
  steps are: the park name keys written by packbuild instead of folded per process, and columns
  decoded a frame at a time where the engine now decodes whole sections.
- **UC1's throughput: 3.3× short with every field, 30× with `near=False`.** Once warm, the trees
  were already built, so prebuilding them changes nothing here. The time is per point: distances
  to the borders of every water body, park and postcode area near the point (great-circle arcs),
  which the engine computes even with `near=False` (water's near entries, offshore distances to
  the nearest country), then building the Results. `near=False` reaching 500,000 points/s needs
  the engine to skip that work when it isn't asked for, which changes what `near=False` returns
  (a decision for #11, not made here). The all-fields budget needs the distance work itself made
  cheaper (one pass over a batch's points sorted along the curve, instead of a search per point).
  We propose revisiting both budgets once those land, rather than now.
- **UC1's memory: the trees were not most of it.** A process holds about 1.0 GB of its own memory
  inflated, 1.45 GB compressed, after 20,000 points: the columns and string tables the engine and
  the Python layers decode and translate, and the border trees of the features the batch touched
  (built per process, from the features' own vertices). Next steps: string columns stored as the
  engine reads them, mapped and shared; and the per-feature border trees prebuilt like the layer
  trees.
- **What CI enforces** (the `budgets` job, on a GitHub runner, over world, can and the packs with
  the largest trees: world-water, usa-parks-local, world-postal): UC3's p50, p99 and resident
  memory; the cold start's CPU time with prebuilt indexes at most 0.85 of the time without; UC1's
  four-process PSS no larger with them. The first run measured 0.69 and 0.97 there (a cold start
  of 1.9 s over those five packs, 380 MB resident). Absolute cold start and throughput are
  reported, not enforced: a shared runner's timings vary too much, and these are the reference
  numbers. UC2 is enforced on arm64 (`uc2-arm64`).
- UC4's tab: the Sandbox draws the map from vector tiles the engine makes in a worker, from
  world-admin's overview bands (docs/sandbox.md, docs/sandbox-rendering.md); the interim GeoJSON
  map is gone. Page, map, engine worker and two lookups under all 32 views stay at 207–209 MB.
- Compressed is slower than inflated, because sections are decoded on demand, and it holds what
  it decodes on the heap: 621 MB peak for UC3 against 557 MB inflated.

## Proposed UC1 budgets

Measured 2026-12-16 on branch `uc1-throughput` (#11), against master as it stood (d03ecd0), on
data 2026.11.1 with all 14 location packs and their prebuilt indexes, in both storage modes. The
machine is the reference desktop above (x86-64, 16 cores), at a load of 6 to 13 from other jobs.
Every figure is the best of interleaved runs with the load noted. The budgets in the UC1 table are
unchanged; this section is for the maintainer to set them.

What changed (the golden corpus, 1,326,079 queries, is byte for byte the same except as noted):

- **Border distances.** A query weighs about ten tree nodes for every edge it measures. Each
  node's bound now comes from the chord (a square root), not an arctangent. Nearest-border
  searches also prune by an upper bound: every cap holds a border point. A "within km?" test
  opens only the caps within reach.
- **One coast search.** A point outside every country polygon used to search for its nearest
  country border up to three times: for the territorial sea, the offshore reference and the sea's
  coast. It now searches once.
- **`near=False` skips the water beside a point.** The searches for lakes, seas and rivers near a
  point are only for `near`. This is the one change to answers, and it awaits the maintainer's
  decision. 120 golden queries differ, all `lookup_many` with `near=False`: 123 water entries are
  no longer listed in `near`. A point on the sea keeps its offshore-country entry.
- **Memory.** A layer's string table is read in place: from the map (inflated), or from the
  section the reader decoded once (compressed), not copied. The per-feature point-in-polygon bands
  hold 4 bytes per edge instead of 8.

Points per second per core, from the CPU time of a 20,000-point batch once warm (`near` on /
`near=False`). In parentheses, `budgets.py uc1`'s wall clock for the first pass after a 1,000-point
warm-up, which still builds the per-feature trees the batch touches:

| | master, inflated | branch, inflated | master, compressed | branch, compressed |
|---|---|---|---|---|
| every field | 19,400 (6,300–11,000) | **34,000** (13,500–13,800) | 19,000 (5,900–6,000) | **32,400** (6,500–6,600) |
| `near=False` | 22,500 (12,900–13,300) | **48,200** (19,000–19,800) | 22,400 (7,700–7,800) | **47,300** (10,100–10,300) |
| scaling, 4 processes | 0.83 | 0.84–0.88 | 0.83–0.84 | 0.71–0.89 |
| 4 processes, summed PSS (`near` / `near=False`) | 4.5 / 3.8–4.1 GB | **3.9–4.05 / 2.9 GB** | 5.7 / 5.0 GB | 5.1–5.2 / 4.2 GB |
| own memory per process after 20k points (`near`) | 991 MB | **842 MB** | 1,387 MB | 1,245 MB |

On 8 processes the branch gives 91,000–97,000 points/s inflated (first pass) against 73,000 on
master. UC3 is unchanged or better: cold start 1.14 s inflated and 1.77 s compressed, p50 0.53 ms,
p99 1.0 / 1.4 ms, resident 500 / 565 MB (master: 532 / 585 MB). UC2 is unchanged: 89–92 MB and a
53 ms first lookup.

**Where a process's memory goes** (inflated, `near`, after 20,000 points, measured per structure):

| Structure | MB |
|---|---|
| per-feature border trees (unit vectors and caps of every feature a distance touched) | 307 |
| point-in-polygon bands (was 281 at 8 bytes an edge) | about 140 |
| columns decoded per process: string codes, numbers as f64, point coordinates, derived ids | 100 |
| string tables (now read in place) | 33 saved |
| Python objects | 30 |
| everything else (names and worldview tables, the engine's caches) | about 200 |

The columns were not the main cost. The per-feature indexes are, and each process still builds
its own. They can be shared like the layer trees, by storing them in the pack (`edges/*` and a
bands section per feature, raw and read in place). Without a format change, a per-machine cache
file of them, written once and memory-mapped by every process, would also share them. The 2 GB
budget for four processes needs one of the two. The same is the answer for **compressed**
storage: whatever a process decodes whole is its own. The reader now keeps one copy of what it
decodes (strings included), but N processes hold N copies. A decoded-cache file shared by the
processes is in effect the inflated form, so the storage policy's advice stands: a machine running
UC1 should keep its packs `inflated` (twice the disk, shared pages).

**Proposed budgets** (for the maintainer to set):

| Budget | Measured (branch) | Proposed |
|---|---|---|
| Throughput, every field | 32,400–34,000 per CPU-second, warm | **≥ 25,000 points/s per core**, warm, either storage |
| Throughput, `near=False` | 47,300–48,200 | **≥ 35,000**, if the water change stands; without it, to measure (estimated 25,000–30,000) |
| Scaling | 0.84–0.89 at 4 processes, about 0.85 at 8 | keep **≥ 0.8 × linear** |
| Memory | 842 MB own per process; 3.9–4.05 GB for 4 inflated | **≤ 1 GB own memory per process** with inflated packs now; ≤ 2 GB for 4 processes once per-feature indexes are shared |

The headroom is about 25%: per-point CPU time moved by about 10% between runs here. A quieter
reference machine is likely 10–20% faster per core, and a GitHub runner about 0.6×. CI should keep
reporting these, not enforcing them, as it does now. 50,000 every field and 500,000 with
`near=False` would need the per-point work itself to change: a point on the sea needs its coast
distance for the water field. Building the Python Results costs about 15% of the time (about 3 µs a
point), a floor for any budget measured through `lookup_many`.

## What every use case shares

- The same answers on every platform for the same packs (#13).
- The minimal pack set computed from the caller's languages, regions and worldviews, so no use
  case pays for data it doesn't use.
- Data whose origin anyone can check: a sources lockfile, reproducible builds, and attested
  published bytes (#15).
