# Use cases and budgets

placewise is optimized for four use cases, each held to budgets of its own for CPU, memory, disk,
network or binary size. What is measured against them is in [benchmarks.md](benchmarks.md).

A change that helps one use case must not break another's budget. When two pull in different
directions (a larger prebuilt index speeds up bulk batches but grows a phone install), the optional
data goes in a separate pack.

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

`benchmarks/budgets.py uc1` measures them over every pack: points per CPU-second on a 20,000-point
batch once warm, one process; scaling at the physical cores or the most processes asked for,
whichever is fewer; memory sampled while all the processes are alive, after the batch.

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
| Bundled `world-admin` pack | ≤ 8 MB compressed |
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

### On a device

The same measurement on a phone (Termux on Android, or any arm64 Linux board), without CI's cgroup:

1. Install Python and `placewise`
   (`pip install --pre placewise --find-links https://github.com/amolvenkataraman/placewise/releases/expanded_assets/v0.3.0-rc.4`),
   and copy `world-admin-<version>.pw` and one country pack's `.pw` to the device (the `uc2-packs`
   CI job uploads both as the `uc2-packs` artifact; `python -m packbuild.world_admin` builds
   world-admin).
2. Reboot, or drop the page cache (`echo 3 > /proc/sys/vm/drop_caches` as root) for a cold read.
3. Run `python benchmarks/budgets.py uc2 --packs world-admin-<version>.pw <country>-<version>.pw`.
   The JSON line gives each budget's number, and stderr says pass or fail. Where cgroups are
   available, `--cap 100M` adds the phone-sized cap.

The engine on the device is the same compiled core as on a desktop, so answers are the same. Only
the numbers differ, and those are what the budgets check.

Technical challenges:

- prebuilt indexes, so nothing is built at runtime;
- lazy layers and touched-pages-only reads;
- range-readable packs;
- no network code in the core (the app supplies a fetcher);
- the same answers as a desktop.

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

A web page runs lookups locally through the npm package `placewise` ([wasm.md](wasm.md)). The
Sandbox is built on it. Download size and tab memory are what limit it, and packs are read over HTTP
range requests.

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

## Checking the budgets

The budgets are checked during development, as experiments, not in CI: on a GitHub runner the same
commit measured 30,000 to 49,400 points per CPU-second, because runners differ about 1.6× in speed.
Check them when a change could move them, and record the result in
[benchmarks.md](benchmarks.md#speed-and-memory).

**The machine.** Quiet and controlled: nothing else running (a load under 1 is the aim; the report
records it), the CPU named in the report, the same machine for every comparison. On a laptop, plug
it in and fix its power profile. `benchmarks/budgets.py` pins each measuring process to a CPU of
its own (one per physical core first), warms it with two passes over its batch, then times five
and takes the best (the median is reported beside it).

**Side by side with the previous release.** `--baseline release` installs the latest placewise on
PyPI into its own environment (once, with uv, under `~/.cache/placewise-budgets`) and runs it and
this tree alternately, `--rounds` times, on the same machine. The report holds each key's best round
for both, and their ratios (this tree / the release). A release before schema 3 (0.1.x) reads the
same data release as schema-2 directories: give them with `--baseline-packs`. `--baseline` also
takes a version (`0.1.0a2`), a wheel, `git:REF` (built from this repository) or a Python with
placewise installed. Where there is no release to compare against, the report is this tree's alone
(`baseline.why` says so); a baseline that can't read its packs gives the same.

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

`--enforce` makes a failed budget exit 1, for scripting a check. `--cap 100M` runs UC2's probes in a
phone-sized systemd scope (memory, no swap, two CPUs); on an arm64 device it is the same command.
`micro` is the engine's regression guards: `validate` on plain numbers ≤ 2 µs a call, and 20,000
nearest-point queries far from every point of a 200,000-point index ≤ 2 s and ≤ 200 MB traced, the
worst of three cases. UC4 in a browser is `pnpm uc4` (docs/wasm.md).

## What every use case shares

- The same answers on every platform for the same packs ([determinism.md](determinism.md)).
- The minimal pack set computed from the caller's languages, regions and worldviews, so no use
  case pays for data it doesn't use.
- Data whose origin anyone can check: a sources lockfile, reproducible builds, and attested
  published bytes.
