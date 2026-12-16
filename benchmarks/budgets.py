"""The use cases' budgets (docs/use-cases.md), measured and checked: one JSON line per use case,
each budget with its number and whether it passes. `--enforce` exits 1 when one fails (CI).

    python benchmarks/budgets.py uc2 --packs world-admin-V.pw can-V.pw [--enforce]
    python benchmarks/budgets.py uc3 --packs DIR [--against DIR] [--enforce [KEY,...]]
    python benchmarks/budgets.py uc1 --packs DIR [--processes 1,2,4] [--against DIR]

- uc2 (mobile, offline): the bundled world-admin plus one country pack. Its size, the regional
  install (the packs' bytes), resident memory after 1,000 lookups and the first lookup's time, in
  a fresh process. CI runs it on arm64 inside a cgroup (scripts/ci/uc2-cgroup.sh) that caps memory
  and CPU like a mid-range phone.
- uc3 (a service): cold start (open and first lookup, fresh process), single-lookup p50 and p99,
  peak resident memory, over every pack given.
- uc1 (batch): points per second per core, every field and near=False, and how throughput
  scales across N processes reading the same packs (memory maps shared through the page cache:
  the sum of the processes' PSS, against N times one).

Timings are wall clock (and, for the cold start, the CPU time it took, which a busy machine
inflates less); points are seeded (uniform on land-heavy latitudes plus populated places).

--against: the same packs without their prebuilt indexes (docs/pack-format.md, "Prebuilt
indexes"), measured the same way: the report adds the ratios (cold start, throughput, memory),
which hold on any machine where the absolute numbers don't. `--enforce` exits 1 when any budget
fails; `--enforce KEY,...` only when one of those does (CI enforces what its runners can
measure: docs/use-cases.md).
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

SEED = 2026
MB = 1_000_000

BUDGETS = {
    "uc1": {"scaling": 0.8, "pts_per_core": 50_000, "pts_per_core_no_near": 500_000, "rss_mb": 2000},
    "uc2": {"world_admin_mb": 5.0, "rss_mb": 100, "first_lookup_ms": 150, "install_mb": 150},
    "uc3": {"cold_start_ms": 1000, "p50_ms": 2.0, "p99_ms": 20.0, "rss_mb": 1000},
}
# what the prebuilt indexes must at least buy, against the same packs without them (--against):
# lower is better for a time or memory ratio, higher for throughput. On the reference machine,
# over packs whose trees are large (world-water, usa-parks-local, world-postal), the cold start
# takes 0.4 to 0.6 of the time (docs/use-cases.md; 0.69 on a GitHub runner, hence 0.85 with room
# for its noise); throughput once warm is the same trees' pass, so only a loss beyond noise fails
RATIOS = {
    "uc1": {"pts_ratio": 0.9, "pss_ratio": 1.0},
    "uc3": {"cold_start_ratio": 0.85, "cold_start_cpu_ratio": 0.85},
}
HIGHER = ("scaling", "pts_per_core", "pts_per_core_no_near", "pts_ratio")

# a fresh process: open, first lookup, then `n` more; prints what it measured
PROBE = r"""
import json, resource, sys, time
import numpy as np
def cpu():
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime
t0, c0 = time.perf_counter(), cpu()
import placewise
geo = placewise.Geocoder(packs=sys.argv[2:])
t1 = time.perf_counter()
lat, lon = json.loads(sys.argv[1])
geo.lookup(lat, lon)
t2, c2 = time.perf_counter(), cpu()
rng = np.random.default_rng(2026)
singles = []
for la, lo in zip(rng.uniform(lat - 2, lat + 2, 1000), rng.uniform(lon - 2, lon + 2, 1000)):
    s = time.perf_counter(); geo.lookup(float(la), float(lo)); singles.append(time.perf_counter() - s)
status = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
kb = lambda k: int(status[k].split()[0])
print(json.dumps({"open_ms": (t1 - t0) * 1e3, "first_ms": (t2 - t1) * 1e3, "cpu_ms": (c2 - c0) * 1e3,
                  "p50_ms": float(np.percentile(singles, 50)) * 1e3,
                  "p99_ms": float(np.percentile(singles, 99)) * 1e3,
                  "rss_mb": kb("VmRSS") / 1e3, "hwm_mb": kb("VmHWM") / 1e3}))
"""

# a worker for uc1: a batch through the packs; prints points per second and its PSS
BATCH = r"""
import json, sys, time
import numpy as np
import placewise
near = sys.argv[1] == "near"
n = int(sys.argv[2])
geo = placewise.Geocoder(packs=sys.argv[3:])
rng = np.random.default_rng(2026 + n)
lat, lon = rng.uniform(-60, 70, n), rng.uniform(-180, 180, n)
geo.lookup_many(lat[:1000], lon[:1000], near=near)  # warm: indexes built
t = time.perf_counter()
geo.lookup_many(lat, lon, near=near)
pts = n / (time.perf_counter() - t)
pss = sum(int(l.split()[1]) for l in open("/proc/self/smaps_rollup") if l.startswith("Pss:")) / 1e3
print(json.dumps({"pts_per_s": pts, "pss_mb": pss}))
"""


def _python():
    return [sys.executable, "-c"]


def _probe(packs, point):
    # UC2_WRAP: a command prefix that runs the probe (only it) inside a cgroup (uc2-cgroup.sh)
    wrap = shlex.split(os.environ.get("UC2_WRAP", ""))
    out = subprocess.run([*wrap, *_python(), PROBE, json.dumps(point), *map(str, packs)], capture_output=True,
                         text=True, check=True)  # fmt: skip
    return json.loads(out.stdout.strip().splitlines()[-1])


def _packs(paths):
    from placewise.store.paths import pack_dirs

    return pack_dirs(paths)


def _check(report, name):
    budget = {**BUDGETS[name], **RATIOS[name]} if name in RATIOS else BUDGETS[name]
    report["budgets"] = {}
    for key, limit in budget.items():
        value = report.get(key)
        if value is None:
            continue
        ok = value >= limit if key in HIGHER else value <= limit
        report["budgets"][key] = {"value": round(value, 3), "limit": limit, "pass": bool(ok)}
    report["pass"] = all(b["pass"] for b in report["budgets"].values())
    return report


def uc2(packs, runs=3):
    """world-admin plus one country pack (or what is given)."""
    packs = _packs(packs)
    admin = [p for p in packs if p.name.startswith("world-admin")]
    probes = [_probe(packs, (45.4215, -75.6972)) for _ in range(runs)]  # Ottawa: the country pack answers
    return _check(
        {
            "use_case": "uc2",
            "packs": [p.name for p in packs],
            "world_admin_mb": admin[0].stat().st_size / MB if admin else None,
            "install_mb": sum(_size(p) for p in packs) / MB,
            "first_lookup_ms": min(p["open_ms"] + p["first_ms"] for p in probes),
            "rss_mb": max(p["hwm_mb"] for p in probes),
            "runs": probes,
        },
        "uc2",
    )


def uc3(packs, runs=3, against=None):
    packs = _packs(packs)
    other = _packs(against) if against else None
    probes, before = [], []
    for _ in range(runs):  # interleaved, so both see the same load
        probes.append(_probe(packs, (48.8566, 2.3522)))
        if other:
            before.append(_probe(other, (48.8566, 2.3522)))
    report = {
        "use_case": "uc3",
        "packs": [p.name for p in packs],
        "cold_start_ms": min(p["open_ms"] + p["first_ms"] for p in probes),
        "cold_start_cpu_ms": min(p["cpu_ms"] for p in probes),
        "p50_ms": min(p["p50_ms"] for p in probes),
        "p99_ms": min(p["p99_ms"] for p in probes),
        "rss_mb": max(p["hwm_mb"] for p in probes),
        "runs": probes,
    }
    if other:
        report["against"] = {
            "packs": [p.name for p in other],
            "cold_start_ms": min(p["open_ms"] + p["first_ms"] for p in before),
            "cold_start_cpu_ms": min(p["cpu_ms"] for p in before),
            "rss_mb": max(p["hwm_mb"] for p in before),
            "runs": before,
        }
        report["cold_start_ratio"] = report["cold_start_ms"] / report["against"]["cold_start_ms"]
        report["cold_start_cpu_ratio"] = report["cold_start_cpu_ms"] / report["against"]["cold_start_cpu_ms"]
    return _check(report, "uc3")


def _batch(packs, mode, points, n):
    command = [*_python(), BATCH, mode, str(points), *packs]
    procs = [subprocess.Popen(command, stdout=subprocess.PIPE, text=True) for _ in range(n)]
    got = [json.loads(p.communicate()[0].strip().splitlines()[-1]) for p in procs]
    return {"pts_per_s": sum(g["pts_per_s"] for g in got), "pss_mb": sum(g["pss_mb"] for g in got)}


def uc1(packs, processes=(1, 2, 4), points=50_000, against=None):
    packs = [str(p) for p in _packs(packs)]
    report = {"use_case": "uc1", "packs": [Path(p).name for p in packs], "points": points, "scaling_runs": {}}
    if against:
        other = [str(p) for p in _packs(against)]
        most = processes[-1]
        mine, theirs = _batch(packs, "near", points, most), _batch(other, "near", points, most)
        report["against"] = {"packs": [Path(p).name for p in other], "processes": most, "near": theirs}
        report["pts_ratio"] = mine["pts_per_s"] / theirs["pts_per_s"]
        report["pss_ratio"] = mine["pss_mb"] / theirs["pss_mb"]
    for mode in ("near", "no_near"):
        per = {}
        for n in processes:
            per[n] = _batch(packs, mode, points, n)
        report["scaling_runs"][mode] = per
        one, most = per[processes[0]], per[processes[-1]]
        if mode == "near":
            report["pts_per_core"] = one["pts_per_s"]
            report["scaling"] = most["pts_per_s"] / (one["pts_per_s"] * processes[-1] / processes[0])
            report["rss_mb"] = most["pss_mb"]
            report["pss_shared"] = most["pss_mb"] / (one["pss_mb"] * processes[-1] / processes[0])
        else:
            report["pts_per_core_no_near"] = one["pts_per_s"]
    report["cores"] = os.cpu_count()
    return _check(report, "uc1")


def _size(path):
    path = Path(path)
    return (
        path.stat().st_size
        if path.is_file()
        else sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    )


def main(argv=None):
    parser = argparse.ArgumentParser(prog="budgets.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("use_case", choices=("uc1", "uc2", "uc3"))
    parser.add_argument("--packs", nargs="+", required=True, help="packs, or folders of them")
    parser.add_argument("--processes", default="1,2,4", help="uc1: process counts")
    parser.add_argument("--points", type=int, default=50_000, help="uc1: points per process")
    parser.add_argument("--against", nargs="+", help="uc1, uc3: the same packs without prebuilt indexes")
    parser.add_argument("--enforce", nargs="?", const="", default=None,
                        help="exit 1 when a budget fails (KEY,...: one of these)")  # fmt: skip
    args = parser.parse_args(argv)
    started = time.monotonic()
    if args.use_case == "uc1":
        procs = tuple(int(n) for n in args.processes.split(","))
        report = uc1(args.packs, procs, args.points, args.against)
    elif args.use_case == "uc3":
        report = uc3(args.packs, against=args.against)
    else:
        report = uc2(args.packs)
    report["seconds"] = round(time.monotonic() - started, 1)
    report["machine"] = os.uname().machine
    print(json.dumps(report))
    keys = [k for k in (args.enforce or "").split(",") if k]
    unknown = [k for k in keys if k not in report["budgets"]]
    if unknown:
        print(f"--enforce: no budget {', '.join(unknown)} measured", file=sys.stderr)
        return 2
    enforced = keys or (list(report["budgets"]) if args.enforce is not None else [])
    for key, b in report["budgets"].items():
        how = "pass" if b["pass"] else ("FAIL" if key in enforced else "fail (reported, not enforced)")
        print(f"{args.use_case} {key}: {b['value']} (budget {b['limit']}): {how}", file=sys.stderr)
    return 1 if any(not report["budgets"][k]["pass"] for k in enforced) else 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
