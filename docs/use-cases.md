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
| Bundled `world-admin` pack (#16) | ≤ 5 MB compressed |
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

Technical challenges:

- no threads, filesystem or C dependencies on the wasm path;
- in-memory and range-read pack access;
- switching worldview and language without refetching geometry.

## Where the budgets stand

Measured 2026-12-15 with `benchmarks/budgets.py` on data 2026.11.1 (a shared x86-64 desktop
under heavy load, so the timings are noisy; UC2's are also what the `uc2-arm64` job enforces).
Schema 3 was measured in both storage modes (docs/pack-format.md, "The storage policy").

| Use case | Budget | Compressed | Inflated | Schema 2 | |
|---|---|---|---|---|---|
| UC1, all 14 packs | scaling across 4 processes ≥ 0.8× | 0.98 | 1.02 | | pass |
| | ≥ 50,000 pts/s per core, every field | 5,700 | 9,000 | | **fail** |
| | ≥ 500,000 pts/s per core, `near=False` | 7,300 | 12,800 | | **fail** |
| | ≤ 2 GB resident (4 processes, PSS) | 5.7 GB | 4.9 GB | | **fail** |
| UC2, world-admin + `can` | world-admin ≤ 5 MB | 4.75 MB | | | pass |
| | resident ≤ 100 MB | 89 MB x86; 94 MB arm64 in the 100 MB cgroup (CI) | | | pass |
| | first lookup ≤ 150 ms | 66–71 ms x86; 91 ms arm64, two CPUs (CI) | | | pass |
| | regional install ≤ 150 MB | 48 MB | | | pass |
| UC3, all 14 packs | cold start ≤ 1 s | 2.9 s | 1.8 s | 1.6 s | **fail** |
| | p50 ≤ 2 ms, p99 ≤ 20 ms | 0.47 / 1.3 ms | 0.49 / 1.0 ms | 0.49 / 1.0 ms | pass |
| | resident ≤ 1 GB | 619 MB | 667 MB | 589 MB | pass |
| UC4, Sandbox over world-admin, Chromium | first lookup ≤ 300 ms | 55–88 ms | | | pass |
| | first-paint data ≤ 10 MB | 0.57 MB of pack; 7.2 MB in all | | | pass |
| | tab ≤ 250 MB | 114–118 MB engine; 360–390 MB with the interim map | | | see below |

- UC1 and UC3's cold start fail for the same reason: the engine builds its indexes at runtime
  (distance trees over every polygon layer, k-d trees over point layers), and the batch path
  computes `near` for every point. Meeting them needs the prebuilt indexes UC2's list already
  names. The per-process memory is those indexes too: the packs' own pages are shared between
  processes (PSS), but each process builds its own trees.
- UC4's tab: the engine and its pack stay at 114–118 MB. The Sandbox's interim map takes the rest
  (countries and admin1 as GeoJSON, tiled in the page), until the map draws world-admin's
  overview bands instead (docs/sandbox-rendering.md). `pnpm uc4` with `UC4_NO_INTERIM=1`
  measures the engine alone.
- Compressed is slower than inflated, because frames are decoded on demand. Since frames are
  read a feature at a time, its peak memory is that of inflated packs, and about 30 MB above
  schema 2.

## What every use case shares

- The same answers on every platform for the same packs (#13).
- The minimal pack set computed from the caller's languages, regions and worldviews, so no use
  case pays for data it doesn't use.
- Data whose origin anyone can check: a sources lockfile, reproducible builds, and attested
  published bytes (#15).
