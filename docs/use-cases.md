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

CI measures these on GitHub's arm64 Linux runner with memory limited by cgroups and a throttled
CPU profile. A documented recipe repeats the measurement on a real device.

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

## What every use case shares

- The same answers on every platform for the same packs (#13).
- The minimal pack set computed from the caller's languages, regions and worldviews, so no use
  case pays for data it doesn't use.
- Data whose origin anyone can check: a sources lockfile, reproducible builds, and attested
  published bytes (#15).
