"""The use cases' budgets (docs/use-cases.md), measured and checked: one JSON line per use case,
each budget with its number and whether it passes. `--enforce` exits 1 when one fails (CI).

    python benchmarks/budgets.py uc2 --packs world-admin-V.pw can-V.pw [--enforce]
    python benchmarks/budgets.py uc3 --packs DIR [--enforce]
    python benchmarks/budgets.py uc1 --packs DIR [--processes 1,2,4]

- uc2 (mobile, offline): the bundled world-admin plus one country pack. Its size, the regional
  install (the packs' bytes), resident memory after 1,000 lookups and the first lookup's time, in
  a fresh process. CI runs it on arm64 inside a cgroup (scripts/ci/uc2-cgroup.sh) that caps memory
  and CPU like a mid-range phone.
- uc3 (a service): cold start (open and first lookup, fresh process), single-lookup p50 and p99,
  peak resident memory, over every pack given.
- uc1 (batch): points per second per core, every field and near=False, and how throughput
  scales across N processes reading the same packs (memory maps shared through the page cache:
  the sum of the processes' PSS, against N times one).

Timings are wall clock; points are seeded (uniform on land-heavy latitudes plus populated places).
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

# a fresh process: open, first lookup, then `n` more; prints what it measured
PROBE = r"""
import json, sys, time
import numpy as np
t0 = time.perf_counter()
import placewise
geo = placewise.Geocoder(packs=sys.argv[2:])
t1 = time.perf_counter()
lat, lon = json.loads(sys.argv[1])
geo.lookup(lat, lon)
t2 = time.perf_counter()
rng = np.random.default_rng(2026)
singles = []
for la, lo in zip(rng.uniform(lat - 2, lat + 2, 1000), rng.uniform(lon - 2, lon + 2, 1000)):
    s = time.perf_counter(); geo.lookup(float(la), float(lo)); singles.append(time.perf_counter() - s)
status = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
kb = lambda k: int(status[k].split()[0])
print(json.dumps({"open_ms": (t1 - t0) * 1e3, "first_ms": (t2 - t1) * 1e3,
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
    budget = BUDGETS[name]
    report["budgets"] = {}
    for key, limit in budget.items():
        value = report.get(key)
        if value is None:
            continue
        ok = value >= limit if key in ("scaling", "pts_per_core", "pts_per_core_no_near") else value <= limit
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


def uc3(packs, runs=3):
    packs = _packs(packs)
    probes = [_probe(packs, (48.8566, 2.3522)) for _ in range(runs)]
    return _check(
        {
            "use_case": "uc3",
            "packs": [p.name for p in packs],
            "cold_start_ms": min(p["open_ms"] + p["first_ms"] for p in probes),
            "p50_ms": min(p["p50_ms"] for p in probes),
            "p99_ms": min(p["p99_ms"] for p in probes),
            "rss_mb": max(p["hwm_mb"] for p in probes),
            "runs": probes,
        },
        "uc3",
    )


def uc1(packs, processes=(1, 2, 4), points=50_000):
    packs = [str(p) for p in _packs(packs)]
    report = {"use_case": "uc1", "packs": [Path(p).name for p in packs], "points": points, "scaling_runs": {}}
    for mode in ("near", "no_near"):
        per = {}
        for n in processes:
            command = [*_python(), BATCH, mode, str(points), *packs]
            procs = [subprocess.Popen(command, stdout=subprocess.PIPE, text=True) for _ in range(n)]
            got = [json.loads(p.communicate()[0].strip().splitlines()[-1]) for p in procs]
            per[n] = {"pts_per_s": sum(g["pts_per_s"] for g in got), "pss_mb": sum(g["pss_mb"] for g in got)}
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
    parser.add_argument("--enforce", action="store_true", help="exit 1 when a budget fails")
    args = parser.parse_args(argv)
    started = time.monotonic()
    if args.use_case == "uc1":
        procs = tuple(int(n) for n in args.processes.split(","))
        report = uc1(args.packs, procs, args.points)
    else:
        report = {"uc2": uc2, "uc3": uc3}[args.use_case](args.packs)
    report["seconds"] = round(time.monotonic() - started, 1)
    report["machine"] = os.uname().machine
    print(json.dumps(report))
    for key, b in report["budgets"].items():
        print(f"{args.use_case} {key}: {b['value']} (budget {b['limit']}): {'pass' if b['pass'] else 'FAIL'}",
              file=sys.stderr)  # fmt: skip
    return 1 if args.enforce and not report["pass"] else 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
