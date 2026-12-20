# Use cases and budgets

placewise is optimized for four use cases. Each one meets different limits: CPU, memory, disk,
network, binary size. Each therefore has its own budgets. They are starting targets for 0.3.0
(epic #19). They are checked during development, as experiments on a quiet, controlled machine
and side by side with the previous release where one can read the same data
([Checking the budgets](#checking-the-budgets)), not in CI: timing and memory on shared CI
runners vary too much to hold them. They are refined once against measurements, then frozen for
the release. The README's "By the numbers" reports what is measured.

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
| Throughput, all fields | ≥ 25,000 points per CPU-second per core, warm |
| Throughput, `near=False` | ≥ 35,000 points per CPU-second per core, warm |
| Memory, one process | ≤ 1 GB of its own (not shared) after a batch, packs inflated |
| Memory, four processes | ≤ 2 GB summed PSS, packs inflated: pack data mapped and shared |

Set by the maintainer on 2026-12-17 from the [measured proposal](#uc1-budgets) (they were 50,000
and 500,000 points/s and 2 GB streamed). `benchmarks/budgets.py uc1` measures them over every
pack: points per CPU-second on a 20,000-point batch once warm, one process; scaling at the
physical cores or the most processes asked for, whichever is fewer; memory sampled while all the
processes are alive, after the batch.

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

CI checks what is deterministic, on GitHub's arm64 Linux runner (`uc2-arm64`): the package
answers from world-admin and `can` as on x86_64, world-admin is within 8 MB and the install within
150 MB. Resident memory and the first lookup are measured on the reference machine
([Checking the budgets](#checking-the-budgets)): `benchmarks/budgets.py uc2 --cap 100M` runs each
probe in a systemd user scope capped at 100 MB with no swap and two CPUs, so a probe whose own
memory outgrows the cap is killed and fails the resident budget (`benchmarks/uc2-cgroup.sh` does
the same with a root cgroup).

**On a device.** The same measurement on a phone (Termux on Android, or any arm64 Linux board),
without CI's cgroup:

1. Install Python and `placewise` (`pip install --pre placewise`), and copy
   `world-admin-<version>.pw` and one country pack's `.pw` to the device (the `uc2-packs` CI job
   uploads both as the `uc2-packs` artifact; `python -m packbuild.world_admin` builds world-admin).
2. Reboot, or drop the page cache (`echo 3 > /proc/sys/vm/drop_caches` as root) for a cold read.
3. Run `python benchmarks/budgets.py uc2 --packs world-admin-<version>.pw <country>-<version>.pw`.
   The JSON line gives each budget's number, and stderr says pass or fail. Where cgroups are
   available, `--cap 100M` adds the phone-sized cap.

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
| UC1, all 14 packs | scaling across 4 processes ≥ 0.8× | 0.98 / 1.02 | 0.96–1.08 / 0.94–0.98 (2026-12-17) | pass |
| | ≥ 25,000 pts per CPU-s per core, every field (was 50,000 pts/s) | 5,700 / 9,000 | 24,600–26,600 / 25,100–26,100, warm, at a load of 15–22 (2026-12-17) | at the edge |
| | ≥ 35,000 pts per CPU-s per core, `near=False` (was 500,000 pts/s) | 7,300 / 12,800 | 38,800–40,400 / 33,100–38,600 (2026-12-17) | at the edge inflated |
| | ≤ 1 GB own per process; ≤ 2 GB for 4 processes (PSS) | 5.7 / 4.9 GB for 4 | 865 MB, 3.61 GB / **230 MB, 1.70 GB** (2026-12-17) | pass inflated |
| UC2, world-admin + `can` | world-admin ≤ 8 MB (5 MB before #16's curve) | 4.76 MB | 7.29 MB at 25 m (was 400 m; 0 faults outside 40 m of a border, #16) | pass |
| | resident ≤ 100 MB | 89 MB x86; 94 MB arm64 (CI) | 91 MB x86 | pass |
| | first lookup ≤ 150 ms | 66–71 ms x86; 91 ms arm64 (CI) | 133 ms x86 at a load of 40 | pass |
| | regional install ≤ 150 MB | 48 MB | 49 MB | pass |
| UC3, all 14 packs | cold start ≤ 1 s | 2.9 / 1.8 s | 2.52 / 1.12 s at a load of 35–50, where the packs without took 5.05 / 2.68 s: 0.50× / 0.42×, so about 1.45 / 0.75 s at the load of "before" | **fail** compressed, pass inflated |
| | p50 ≤ 2 ms, p99 ≤ 20 ms | 0.47 / 1.3 ms; 0.49 / 1.0 ms | 0.98 / 7.8 ms; 0.92 / 6.7 ms, under load | pass |
| | resident ≤ 1 GB | 619 / 667 MB | 621 / 557 MB (700 / 711 without) | pass |
| UC4, Sandbox over world-admin, Chromium | first lookup ≤ 300 ms | 55–88 ms | 94–125 ms from the click, the map drawn from engine tiles (engine 13–22 ms; 150–330 ms at a load of 30–44) | pass |
| | first-paint data ≤ 10 MB | 0.57 MB of pack; 7.2 MB in all | 1.8 MB of pack; 5.9 MB in all, tiles included | pass |
| | tab ≤ 250 MB | 114–118 MB engine; 360–390 MB with the interim map | 207–209 MB, the map included; 265–297 MB since the map fills the window (#48, docs/sandbox.md) | **fail** since #48 |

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
- **UC1** (2026-12-17): the budgets are the ones the maintainer set from the measured proposal,
  and with the per-feature indexes shared ([UC1 budgets](#uc1-budgets)) inflated packs meet the
  memory budgets with room: 230 MB own per process and 1.70 GB for four. The throughput budgets
  sit at the edge of what this machine measures under load.
- **Not in CI** (since 2026-12-17): the `budgets` job that measured UC1 and UC3 on a GitHub
  runner is gone, by the maintainer's decision; [Checking the budgets](#checking-the-budgets) is
  how they are checked now.
- UC4's tab: the Sandbox draws the map from vector tiles the engine makes in a worker, from
  world-admin's overview bands (docs/sandbox.md, docs/sandbox-rendering.md); the interim GeoJSON
  map is gone. Page, map, engine worker and two lookups under all 32 views stayed at 207–209 MB; the
  full-window map of #48 draws twice the tiles and takes 265–297 MB.
- Compressed is slower than inflated, because sections are decoded on demand, and it holds what
  it decodes on the heap: 621 MB peak for UC3 against 557 MB inflated.

## UC1 budgets

### Shared per-feature indexes (2026-12-17)

Measured on branch `uc1-shared` against master (032ef94), on data 2026.11.1 with all 14
location packs, `benchmarks/budgets.py uc1 --processes 1,4 --points 20000`, two interleaved
rounds on the reference desktop at a load of 15 to 22 from other jobs. Inflated means installed
as the store now installs them, with the per-feature indexes added (docs/pack-format.md,
"Per-feature indexes"); compressed is the published packs, unchanged.

| Budget | master, inflated | branch, inflated | master, compressed | branch, compressed |
|---|---|---|---|---|
| ≥ 25,000 pts per CPU-s, every field | 25,700–29,800 | **25,100–26,100** (27,000–27,400 best of 2 interleaved) | 25,100–26,700 | 24,600–26,600 |
| ≥ 35,000, `near=False` | 35,500–40,300 | **33,100–33,900** (38,500–38,600 best of 2) | 34,600–35,100 | 38,800–40,400 |
| scaling ≥ 0.8, 4 processes | 0.85–0.94 | **0.94–0.98** | 0.78–0.95 | 0.96–1.08 |
| ≤ 1 GB own memory per process | 846 MB | **230 MB** | 1,247 MB | 865 MB |
| ≤ 2 GB summed PSS, 4 processes | 3.87 GB | **1.70 GB** | 5.14 GB | 3.61 GB |

Inflated packs meet every budget but `near=False`'s throughput, which sits at the budget's edge
in both trees: per-point CPU time moves by about 10% between runs at this load, and a flat
profile of four passes over the batch takes 15% fewer samples on the branch than on master. The
feature trees now compute their edges' unit vectors from the vertices for each measured leaf
(a few percent of the time with `near`), where a process used to hold them. Compressed packs
meet the memory budgets per process but not for four: what a process decodes is its own, so UC1
should keep its packs `inflated`, as the storage policy says.

What changed:

- **Per-feature indexes shared.** Every feature's border tree and point-in-polygon bands are
  stored as raw sections (`<layer>/ftree/*`, `<layer>/pip/*`) and read in place from the map, so
  four processes hold one copy. The store adds them when it inflates a pack; published packs leave
  them out, so downloads and UC2's install are unchanged (they would grow the 14 packs from
  382.5 MB to 1,016 MB, `can` to 200.8 MB). Installed inflated, the 14 packs grow from 847 MB to
  1,480 MB; inflating them all takes about 17 s.
- **Strings read in place.** A string column's codes are its stored byte offsets, and the names
  tables and derived ids are read from the map, so no process builds a table of starts or copies
  codes.
- **Answers.** The golden corpus (1,326,079 queries) is byte for byte the same, inflated and
  compressed.

Where a process's own memory went (inflated, `near`, after 20,000 points): 837 MB before; 355 MB
with the per-feature indexes shared; 276 MB with string columns read in place; 225 MB with the
names tables and derived ids read in place too. Most of the rest is columns decoded to f64 or
translated per process (numbers, coordinates, the Python layers' arrays) and the engine's caches.

The other use cases, same runs:

| | master | branch |
|---|---|---|
| UC3 cold start, inflated / compressed | 1.48 / 2.08–2.22 s | **0.64–0.76 / 1.39–1.56 s** |
| UC3 p50 / p99 | 0.55–0.66 / 1.0–1.8 ms | 0.57–0.82 / 1.1–1.6 ms |
| UC3 resident, inflated / compressed | 501 / 566 MB | **362 / 446 MB** |
| UC2 world-admin + `can`: resident, first lookup, install | 90 MB, 64–86 ms, 49.4 MB | 83 MB, 65–78 ms, 49.4 MB |

UC4 is unchanged: a range reader, as the Sandbox and Node use, never reads the per-feature
sections and builds each feature's indexes as before, and the published packs it reads are the
same bytes.

**Why not CI.** CI enforced these for a day (2026-12-17) on a GitHub runner, over world, can,
world-water, usa-parks-local and world-postal inflated with the per-feature indexes. Memory and
scaling held on every run (175–190 MB own memory, 1.19–1.25 GB for four processes, scaling
0.97–1.00), but `near=False`'s throughput measured 30,000 to 49,400 points per CPU-second on the
same commit, runner to runner, while the passes within one run were within 2% of each other: the
runners differ about 1.6× in speed. The job was dropped (see [Checking the budgets](#checking-the-budgets)).

### Proposed budgets (2026-12-16)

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

## Checking the budgets

The budgets are checked during development, as experiments, not in CI: on a GitHub runner the same
commit measured 30,000 to 49,400 points per CPU-second (runners differ about 1.6× in speed), which
no budget of ±25% survives. Check them when a change could move them, and record the result here.

**The machine.** Quiet and controlled: nothing else running (a load under 1 is the aim; the report
records it), the CPU named in the report, the same machine for every comparison. On a laptop, plug
it in and fix its power profile. `benchmarks/budgets.py` pins each measuring process to a CPU of
its own (one per physical core first), warms it with two passes over its batch, then times five
and takes the best (the median is reported beside it).

**Side by side with the previous release.** `--baseline release` installs the latest placewise on
PyPI into its own environment (once, with uv, under `~/.cache/placewise-budgets`) and runs it and
this tree alternately, `--rounds` times, on the same machine. The report holds each key's best
round for both, and their ratios (this tree / the release). A release before schema 3 (0.2.x and
earlier) reads the same data release as schema-2 directories: give them with `--baseline-packs`.
`--baseline` also takes a version (`0.1.0a2`), a wheel, `git:REF` (built from this repository) or
a Python with placewise installed. Where there is no release to compare against, the report is
this tree's alone (`baseline.why` says so); a baseline that can't read its packs gives the same.

```sh
uv sync --reinstall-package placewise              # this tree, its extension built release
P=…/2026.11.1                                       # the data release as .pw (schema 3)
S2=…/2026.11.1-dirs                                 # the same as schema-2 directories, for the release
I=…/inflated                                        # the .pw packs inflated as the store installs them
B="--baseline release --baseline-packs $S2 --rounds 3"
uv run python benchmarks/budgets.py uc1 --packs $I --processes 1,4 --points 20000 $B
uv run python benchmarks/budgets.py uc1 --packs $P --processes 1,4 --points 20000 $B
uv run python benchmarks/budgets.py uc3 --packs $I $B
uv run python benchmarks/budgets.py uc3 --packs $P $B
uv run python benchmarks/budgets.py uc2 --packs world-admin-V.pw $P/can-V.pw --cap 100M \
  --baseline release --baseline-packs $S2/world-V $S2/can-V --rounds 3
uv run python benchmarks/budgets.py micro
```

`--enforce` makes a failed budget exit 1, for scripting a check. `--cap 100M` runs UC2's probes in
a phone-sized systemd scope (memory, no swap, two CPUs); on an arm64 device it is the same
command. `micro` is the engine's regression guards that used to be timing asserts in the unit
tests: `validate` on plain numbers ≤ 2 µs a call, and 20,000 nearest-point queries far from every
point of a 200,000-point index ≤ 2 s and ≤ 200 MB traced, the worst of three cases (the tests
still check their answers). UC4 in a browser is `pnpm uc4` (docs/wasm.md).

**The reference machine's results** (2026-12-17, master 6f31ef8 with this procedure, data
2026.11.1, all 14 location packs; AMD Ryzen 7 7800X3D, 8 cores, 16 threads, a desktop shared
with other jobs at a load of 6 to 13, so not yet the quiet machine above. The baseline is placewise
0.1.0a2, the latest on PyPI, over the same data as schema-2 directories: 0.2.0 was never
published):

| Use case | Budget | This tree, inflated | This tree, compressed | 0.1.0a2 | |
|---|---|---|---|---|---|
| UC1 | ≥ 25,000 pts per CPU-s, every field | 32,900 (median 32,400; rounds 32,600–32,900) | 31,700 | 22,000 | pass |
| | ≥ 35,000, `near=False` | 46,700 (median 45,600; rounds 45,800–46,700) | 45,100 | 26,400 | pass |
| | scaling ≥ 0.8, 4 processes | 0.99 | 0.99 | 0.91 | pass |
| | ≤ 1 GB own memory per process | 230 MB | 866 MB | 2,818 MB | pass |
| | ≤ 2 GB, 4 processes' PSS | 1.57 GB | 3.62 GB | 7.8 GB | pass inflated |
| UC3 | cold start ≤ 1 s | 0.57 s | 1.24 s | 1.40–1.42 s | pass inflated |
| | p50 ≤ 2 ms, p99 ≤ 20 ms | 0.53 / 0.94 ms | 0.53 / 1.37 ms | 5.3–5.4 / 8.9–9.8 ms | pass |
| | resident ≤ 1 GB | 361 MB | 447 MB | 1,817 MB | pass |
| UC2 | world-admin + `can`: resident ≤ 100 MB | 84 MB | | 781 MB (world + can) | pass |
| | first lookup ≤ 150 ms | 59 ms | | 250 ms | pass |
| | install ≤ 150 MB; world-admin ≤ 8 MB | 49.4 MB; 4.76 MB | | 141 MB | pass |
| micro | `validate` ≤ 2 µs a call | 0.12 µs | | | pass |
| | remote nearest queries ≤ 2 s, ≤ 200 MB traced | 0.09 s, 0.006 MB | | | pass |

Compressed packs fail UC1's four-process memory and UC3's cold start; the storage policy keeps
packs `inflated` for both. UC1 inflated is the best of three alternating rounds; the other rows
one round; UC2 with `--cap 100M` gave the same (84 MB, 62 ms).

## What every use case shares

- The same answers on every platform for the same packs (#13).
- The minimal pack set computed from the caller's languages, regions and worldviews, so no use
  case pays for data it doesn't use.
- Data whose origin anyone can check: a sources lockfile, reproducible builds, and attested
  published bytes (#15).
