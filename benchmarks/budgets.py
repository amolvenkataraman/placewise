"""The use cases' budgets (docs/use-cases.md), measured and checked: one JSON line per use case,
each budget with its number and whether it passes. A development experiment, run on a quiet,
controlled machine (docs/use-cases.md, "Checking the budgets"), not in CI: timings and memory
on shared runners vary too much to hold a budget.

    python benchmarks/budgets.py uc2 --packs world-admin-V.pw can-V.pw [--cap 100M] [--enforce]
    python benchmarks/budgets.py uc3 --packs DIR [--against DIR] [--enforce [KEY,...]]
    python benchmarks/budgets.py uc1 --packs DIR [--processes 1,4] [--against DIR] [--enforce [KEY,...]]
    python benchmarks/budgets.py uc1 --packs DIR --baseline release [--baseline-packs DIR] [--rounds 3]
    python benchmarks/budgets.py micro [--enforce]

--baseline: side by side with another version of placewise on the same machine, the two run
alternately for --rounds rounds; the report holds both (each key's best round) and their ratios
(this tree / the baseline). The baseline is `release` (the latest on PyPI), a version (`0.1.0a2`),
a wheel, `git:REF` (built from this repository), or a Python executable with placewise installed.
Its environment is made once with uv, under --baseline-env. A release that can't read these
packs (before schema 3: 0.2.x and earlier) takes --baseline-packs, the same data in its form.
With no release to compare against (`release` finds none), the report is this tree's alone.

- uc2 (mobile, offline): the bundled world-admin plus one country pack. Its size, the regional
  install (the packs' bytes), resident memory after 1,000 lookups and the first lookup's time, in
  a fresh process. --cap 100M runs each probe in a systemd user scope capped like a mid-range
  phone (that memory, no swap, two CPUs): a probe that outgrows it is killed, and fails the
  resident budget. benchmarks/uc2-cgroup.sh does the same with a root cgroup.
- uc3 (a service): cold start (open and first lookup, fresh process), single-lookup p50 and p99,
  peak resident memory, over every pack given.
- micro: the engine's guards against regressions that once cost seconds or gigabytes, in this
  process (no packs): `validate` on plain numbers (µs per call), and nearest-point queries far
  from every point of a 200,000-point index, the worst of three cases (seconds, traced MB).
  tests/geo/test_coords.py and tests/packs/test_pack_nearest.py check their answers.
- uc1 (batch): points per CPU-second once warm, every field and near=False: each process passes
  over its batch twice to warm it, then --passes more, timed; the budget takes a process's best
  pass (the median is reported). How throughput scales across processes reading the same packs,
  up to the machine's physical cores (the median pass's wall clock, the processes started
  together). Each process is pinned to a CPU of its own, one per physical core first. Each
  process's own memory (anonymous PSS: what it holds that no other process shares) and the summed
  PSS of the most processes (memory maps shared through the page cache), sampled while all are
  alive. The report names the CPU: runners of one kind differ in speed.

Timings are wall clock (and, for the cold start, the CPU time it took, which a busy machine
inflates less); points are seeded (uniform on land-heavy latitudes plus populated places).

--against: the same packs without their prebuilt indexes (docs/pack-format.md, "Prebuilt
indexes"), measured the same way: the report adds the ratios (cold start, throughput, memory),
which hold on any machine where the absolute numbers don't. `--enforce` exits 1 when any budget
fails; `--enforce KEY,...` only when one of those does.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

SEED = 2026
MB = 1_000_000

BUDGETS = {
    # own_mb holds for inflated packs (the storage policy's choice for UC1); pss_mb is for 4
    # processes
    "uc1": {
        "scaling": 0.8,
        "pts_per_core": 25_000,
        "pts_per_core_no_near": 35_000,
        "own_mb": 1000,
        "pss_mb": 2000,
    },
    "uc2": {"world_admin_mb": 8.0, "rss_mb": 100, "first_lookup_ms": 150, "install_mb": 150},
    "uc3": {"cold_start_ms": 1000, "p50_ms": 2.0, "p99_ms": 20.0, "rss_mb": 1000},
    # once 25 s and 13 GB for 20,000 mid-ocean queries (tests/packs/test_pack_nearest.py)
    "micro": {"validate_us": 2.0, "nearest_s": 2.0, "nearest_mb": 200},
}
# what the prebuilt indexes must at least buy, against the same packs without them (--against):
# lower is better for a time or memory ratio, higher for throughput. On the reference machine,
# over packs whose trees are large (world-water, usa-parks-local, world-postal), the cold start
# takes 0.4 to 0.6 of the time (docs/benchmarks.md), hence 0.85 with room for noise; throughput
# once warm is the same trees' pass, so only a loss beyond noise fails
RATIOS = {
    "uc1": {"pts_ratio": 0.9, "pss_ratio": 1.0},
    "uc3": {"cold_start_ratio": 0.85, "cold_start_cpu_ratio": 0.85},
}
HIGHER = (
    "scaling",
    "pts_per_core",
    "pts_per_core_median",
    "pts_per_core_no_near",
    "pts_per_core_no_near_median",
    "pts_ratio",
)
# the interpreter the measuring processes run: this tree's, or a baseline's (--baseline)
PYTHON = sys.executable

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

# a worker for uc1: pinned to a CPU (argv[3], -1: not), it passes over a batch twice to warm the
# packs, then waits for "go" and times argv[4] passes more; it waits on stdin until its memory is
# sampled
BATCH = r"""
import json, os, statistics, sys, time
import numpy as np
import placewise
near = sys.argv[1] == "near"
n, cpu, passes = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
if cpu >= 0:
    os.sched_setaffinity(0, {cpu})
geo = placewise.Geocoder(packs=sys.argv[5:])
rng = np.random.default_rng(2026 + n)
lat, lon = rng.uniform(-60, 70, n), rng.uniform(-180, 180, n)
for _ in range(2):
    geo.lookup_many(lat, lon, near=near)
print("ready", flush=True)
sys.stdin.readline()
walls, cpus = [], []
for _ in range(passes):
    t, c = time.perf_counter(), time.process_time()
    geo.lookup_many(lat, lon, near=near)
    walls.append(n / (time.perf_counter() - t))
    cpus.append(n / (time.process_time() - c))
print(json.dumps({"pts_per_s": statistics.median(walls), "pts_per_cpu_s": max(cpus),
                  "pts_per_cpu_s_median": statistics.median(cpus)}), flush=True)
sys.stdin.read()
"""


def _cpus():
    """The CPUs this process may run on, one per physical core first (Linux; else unordered)."""
    allowed = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else []
    try:
        core, cpu = {}, None
        with open("/proc/cpuinfo") as f:
            for line in f:
                key, _, value = line.partition(":")
                key, value = key.strip(), value.strip()
                if key == "processor":
                    cpu = int(value)
                    core[cpu] = [None, None]
                elif key == "physical id" and cpu is not None:
                    core[cpu][0] = value
                elif key == "core id" and cpu is not None:
                    core[cpu][1] = value
    except OSError:
        return allowed
    seen, first, rest = set(), [], []
    for c in allowed:
        key = tuple(core.get(c, (None, c)))
        (rest if key in seen else first).append(c)
        seen.add(key)
    return first + rest


def _cpu_model():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.partition(":")[2].strip()
    except OSError:
        pass
    return None


def _physical_cores():
    """Physical cores (Linux: distinct core ids per package), else the CPU count."""
    try:
        seen, core = set(), {}
        with open("/proc/cpuinfo") as f:
            lines = f.read().splitlines()
        for line in lines:
            key, _, value = line.partition(":")
            core[key.strip()] = value.strip()
            if not line.strip():
                seen.add((core.get("physical id"), core.get("core id")))
                core = {}
        if core:
            seen.add((core.get("physical id"), core.get("core id")))
        seen.discard((None, None))
        return len(seen) or os.cpu_count() or 1
    except OSError:
        return os.cpu_count() or 1


def _memory(pid):
    roll = {}
    with open(f"/proc/{pid}/smaps_rollup") as f:
        lines = f.read().splitlines()
    for line in lines:
        key, _, value = line.partition(":")
        if value.split() and value.split()[0].isdigit():
            roll[key] = int(value.split()[0]) / 1e3
    return roll


def _python():
    return [PYTHON, "-c"]


def _env():
    """The measuring processes' environment: a baseline's interpreter must not import this tree's
    placewise through PYTHONPATH."""
    env = dict(os.environ)
    if PYTHON != sys.executable:
        env.pop("PYTHONPATH", None)
    return env


def _probe(packs, point):
    # UC2_WRAP: a command prefix that runs the probe (only it) inside a cgroup (uc2-cgroup.sh)
    wrap = shlex.split(os.environ.get("UC2_WRAP", ""))
    out = subprocess.run([*wrap, *_python(), PROBE, json.dumps(point), *map(str, packs)], capture_output=True,
                         text=True, check=True, env=_env())  # fmt: skip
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


def _cap_wrap(cap):
    """A command prefix running a probe in a systemd user scope capped like a phone."""
    return f"systemd-run --user --scope --quiet -p MemoryMax={cap} -p MemorySwapMax=0 -p CPUQuota=200%"


def uc2(packs, runs=3, cap=None):
    """world-admin plus one country pack (or what is given); with `cap` (`100M`), each probe in a
    scope capped at that memory, no swap and two CPUs."""
    packs = _packs(packs)
    admin = [p for p in packs if p.name.startswith("world-admin")]
    saved = os.environ.get("UC2_WRAP")
    if cap:
        os.environ["UC2_WRAP"] = _cap_wrap(cap)
    try:
        probes = []
        for _ in range(runs):  # Ottawa: the country pack answers
            try:
                probes.append(_probe(packs, (45.4215, -75.6972)))
            except subprocess.CalledProcessError as e:
                if not cap:
                    raise
                # killed by the cap: over the resident budget
                probes.append({"open_ms": math.inf, "first_ms": math.inf, "hwm_mb": math.inf,
                               "killed": e.returncode})  # fmt: skip
    finally:
        if saved is None:
            os.environ.pop("UC2_WRAP", None)
        else:
            os.environ["UC2_WRAP"] = saved
    return _check(
        {
            "use_case": "uc2",
            "packs": [p.name for p in packs],
            "world_admin_mb": admin[0].stat().st_size / MB if admin else None,
            "install_mb": sum(_size(p) for p in packs) / MB,
            "first_lookup_ms": min(p["open_ms"] + p["first_ms"] for p in probes),
            "rss_mb": max(p["hwm_mb"] for p in probes),
            "cap": cap,
            "runs": probes,
        },
        "uc2",
    )


def _mixed_points(rng, n):
    """Uniform over the sphere plus tight clusters (tests/packs/test_pack_nearest.py's)."""
    u = n // 2
    lat, lon = np.degrees(np.arcsin(rng.uniform(-1, 1, u))), rng.uniform(-180, 180, u)
    centres = [(48.8, 2.3), (35.7, 139.7), (-17.5, 179.95), (89.5, 0.0), (-89.0, 45.0), (0.0, -179.99)]
    per = (n - u) // len(centres)
    for clat, clon in centres:
        lat = np.concatenate([lat, np.clip(clat + rng.normal(0, 0.3, per), -90, 90)])
        lon = np.concatenate([lon, (clon + rng.normal(0, 0.3, per) + 180) % 360 - 180])
    return lat, lon


def micro(repeats=5):
    """`validate` per call, and remote nearest-point queries' time and traced memory: each the
    best of `repeats`, the queries the worst of three cases."""
    import tracemalloc

    from placewise.geo import coords, haversine
    from placewise.packs import PointIndex

    lat0, lon0 = 43.6425662, -79.3870568
    coords.validate(lat0, lon0)
    per_call = []
    for _ in range(repeats):
        t = time.perf_counter()
        for _ in range(20_000):
            coords.validate(lat0, lon0)
            coords.validate(90, -180)
        per_call.append((time.perf_counter() - t) / 40_000 * 1e6)
    # a world of points with an empty ocean, and queries far out in it
    ocean, empty_km = (-35.0, -125.0), 3000.0
    rng = np.random.default_rng(21)
    lat, lon = _mixed_points(rng, 215_000)
    keep = haversine(ocean[0], ocean[1], lat, lon) > empty_km
    index = PointIndex(lat[keep][:200_000], lon[keep][:200_000])
    qlat, qlon = np.degrees(np.arcsin(rng.uniform(-1, 1, 800_000))), rng.uniform(-180, 180, 800_000)
    far = haversine(ocean[0], ocean[1], qlat, qlon) < empty_km - 500
    rng = np.random.default_rng(22)
    world = np.degrees(np.arcsin(rng.uniform(-1, 1, 20_000))), rng.uniform(-180, 180, 20_000)
    cases = {
        "ocean k=1": (qlat[far][:20_000], qlon[far][:20_000], 1, None),
        "ocean k=8": (qlat[far][:20_000], qlon[far][:20_000], 8, None),
        "world k=8 within 500 km": (*world, 8, 500.0),
    }
    runs = {}
    for name, (ql, qo, k, max_km) in cases.items():
        index.nearest(ql[:10], qo[:10], k=k, max_km=max_km)  # the index built outside the timing
        seconds, peaks = [], []
        for _ in range(repeats):
            tracemalloc.start()
            t = time.perf_counter()
            try:
                index.nearest(ql, qo, k=k, max_km=max_km)
                seconds.append(time.perf_counter() - t)
                peaks.append(tracemalloc.get_traced_memory()[1] / MB)
            finally:
                tracemalloc.stop()
        runs[name] = {"seconds": min(seconds), "traced_mb": min(peaks)}
    return _check(
        {
            "use_case": "micro",
            "validate_us": min(per_call),
            "nearest_s": max(r["seconds"] for r in runs.values()),
            "nearest_mb": max(r["traced_mb"] for r in runs.values()),
            "nearest": runs,
            "cpu": _cpu_model(),
        },
        "micro",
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


def _batch(packs, mode, points, n, passes=5):
    """n processes, each pinned to a CPU, warm the packs, then pass over their batch `passes`
    times, started together; their memory is sampled while all are alive."""
    cpus = _cpus()
    procs = [
        subprocess.Popen(
            [
                *_python(),
                BATCH,
                mode,
                str(points),
                str(cpus[i % len(cpus)] if cpus else -1),
                str(passes),
                *packs,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=_env(),
        )
        for i in range(n)
    ]
    try:
        for p in procs:
            if p.stdout.readline().strip() != "ready":
                raise RuntimeError("a uc1 worker failed")
        for p in procs:
            p.stdin.write("go\n")
            p.stdin.flush()
        got = [json.loads(p.stdout.readline()) for p in procs]
        mem = [_memory(p.pid) for p in procs]
    finally:
        for p in procs:
            p.stdin.close()
            p.wait()
    return {
        "pts_per_s": sum(g["pts_per_s"] for g in got),
        "pts_per_cpu_s": min(g["pts_per_cpu_s"] for g in got),
        "pts_per_cpu_s_median": min(g["pts_per_cpu_s_median"] for g in got),
        "pss_mb": sum(m["Pss"] for m in mem),
        "own_mb": max(m["Pss_Anon"] for m in mem),
    }


def uc1(packs, processes=(1, 4), points=50_000, against=None, passes=5):
    packs = [str(p) for p in _packs(packs)]
    report = {"use_case": "uc1", "packs": [Path(p).name for p in packs], "points": points, "scaling_runs": {}}
    cores = _physical_cores()
    # scaling up to the physical cores: the most processes asked for, or the cores when fewer
    wide = min(max(processes), cores)
    counts = sorted({*processes, wide})
    if against:
        other = [str(p) for p in _packs(against)]
        most = counts[-1]
        mine, theirs = (
            _batch(packs, "near", points, most, passes),
            _batch(other, "near", points, most, passes),
        )
        report["against"] = {"packs": [Path(p).name for p in other], "processes": most, "near": theirs}
        report["pts_ratio"] = mine["pts_per_cpu_s"] / theirs["pts_per_cpu_s"]
        report["pss_ratio"] = mine["pss_mb"] / theirs["pss_mb"]
    for mode in ("near", "no_near"):
        per = {n: _batch(packs, mode, points, n, passes) for n in counts}
        report["scaling_runs"][mode] = per
        one = per[counts[0]]
        if mode == "near":
            report["pts_per_core"] = one["pts_per_cpu_s"]
            report["pts_per_core_median"] = one["pts_per_cpu_s_median"]
            report["scaling"] = per[wide]["pts_per_s"] / (one["pts_per_s"] * wide / counts[0])
            report["scaling_processes"] = wide
            report["own_mb"] = max(r["own_mb"] for r in per.values())
            report["pss_mb"] = per[counts[-1]]["pss_mb"]
            report["pss_processes"] = counts[-1]
            report["pss_shared"] = per[counts[-1]]["pss_mb"] / (one["pss_mb"] * counts[-1] / counts[0])
        else:
            report["pts_per_core_no_near"] = one["pts_per_cpu_s"]
            report["pts_per_core_no_near_median"] = one["pts_per_cpu_s_median"]
    report["cores"] = os.cpu_count()
    report["physical_cores"] = cores
    report["cpu"] = _cpu_model()
    report["passes"] = passes
    report["load"] = round(os.getloadavg()[0], 1)
    return _check(report, "uc1")


def _size(path):
    path = Path(path)
    return (
        path.stat().st_size
        if path.is_file()
        else sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    )


def _uv():
    return shutil.which("uv") or "uv"


def _latest_release():
    """The latest placewise on PyPI, or None (none, or PyPI unreachable)."""
    import urllib.request

    try:
        with urllib.request.urlopen("https://pypi.org/pypi/placewise/json", timeout=20) as r:
            return json.load(r)["info"]["version"]
    except Exception:  # offline, or not published: no baseline
        return None


def baseline_python(spec, env_root):
    """(python, label) for --baseline `spec`, making its environment once; (None, why) when there
    is no such release."""
    path = Path(spec)
    if path.is_file() and path.suffix != ".whl":
        return str(path), str(path)
    if spec == "release":
        version = _latest_release()
        if version is None:
            return None, "no placewise release found on PyPI"
        spec = version
    if path.suffix == ".whl":
        key, requirement, label = path.stem, str(path.resolve()), path.name
    elif spec.startswith("git:"):
        repo = Path(__file__).resolve().parent.parent
        sha = subprocess.run(["git", "-C", str(repo), "rev-parse", spec[4:]], capture_output=True, text=True,
                             check=True).stdout.strip()  # fmt: skip
        key, label = f"git-{sha[:12]}", f"{spec} ({sha[:12]})"
        requirement = f"placewise @ git+file://{repo}@{sha}"
    else:
        key, requirement, label = f"pypi-{spec}", f"placewise=={spec}", f"placewise {spec}"
    env = Path(env_root) / key
    python = env / "bin" / "python"
    if not (env / ".ready").exists():
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        subprocess.run([_uv(), "venv", "--quiet", "--python", version, str(env)], check=True)
        subprocess.run([_uv(), "pip", "install", "--quiet", "--python", str(python), "numpy", requirement],
                       check=True)  # fmt: skip
        (env / ".ready").write_text(label + "\n")
    return str(python), label


def _best(reports, name):
    """Each measured key's best value over rounds (the highest for throughput and scaling, the
    lowest for times and memory)."""
    keys = [*BUDGETS[name], *RATIOS.get(name, {})]
    keys += [k for k in ("pts_per_core_median", "pts_per_core_no_near_median", "cold_start_cpu_ms")
             if k in reports[0]]  # fmt: skip
    best = {}
    for key in keys:
        values = [r[key] for r in reports if r.get(key) is not None]
        if values:
            best[key] = max(values) if key in HIGHER else min(values)
    return best


def side_by_side(measure, name, packs, baseline_packs, baseline, rounds):
    """`measure(packs)` with this tree and with `baseline` (python, label), alternately. A baseline
    that can't measure (it can't read its packs, say) leaves this tree's report alone, with why."""
    global PYTHON
    mine, theirs, why = [], [], None
    for r in range(rounds):
        order = [("mine", packs), ("theirs", baseline_packs)]
        for who, p in order if r % 2 == 0 else order[::-1]:
            if who == "theirs" and why:
                continue
            PYTHON = sys.executable if who == "mine" else baseline[0]
            try:
                (mine if who == "mine" else theirs).append(measure(p))
            except (subprocess.CalledProcessError, RuntimeError, json.JSONDecodeError) as e:
                if who == "mine":
                    raise
                why = f"{baseline[1]} could not measure {[Path(x).name for x in baseline_packs]}: {e}"
            finally:
                PYTHON = sys.executable
    best = _best(mine, name)
    context = (
        "packs",
        "points",
        "passes",
        "scaling_processes",
        "pss_processes",
        "cores",
        "physical_cores",
        "cpu",
    )
    report = _check({"use_case": name, **{k: mine[-1][k] for k in context if k in mine[-1]}, **best}, name)
    report["load"] = round(os.getloadavg()[0], 1)
    if why:
        report["baseline"] = {"version": baseline[1], "why": why}
        report["rounds"] = {"this": mine}
        return report
    base = _best(theirs, name)
    names = [Path(p).name for p in _packs(baseline_packs)]
    report["baseline"] = {"version": baseline[1], "packs": names, **base}
    report["ratios"] = {k: v / base[k] for k, v in best.items() if base.get(k)}
    report["rounds"] = {"this": mine, "baseline": theirs}
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(prog="budgets.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("use_case", choices=("uc1", "uc2", "uc3", "micro"))
    parser.add_argument("--packs", nargs="+", help="packs, or folders of them (every use case but micro)")
    parser.add_argument(
        "--cap", help="uc2: each probe in a scope capped at this memory (100M), no swap, 2 CPUs"
    )
    parser.add_argument(
        "--processes",
        default="1,4",
        help="uc1: process counts (scaling also at the physical cores, when fewer)",
    )
    parser.add_argument("--points", type=int, default=50_000, help="uc1: points per process")
    parser.add_argument("--passes", type=int, default=5, help="uc1: timed passes per process, once warm")
    parser.add_argument("--against", nargs="+", help="uc1, uc3: the same packs without prebuilt indexes")
    parser.add_argument(
        "--baseline", help="side by side with: release, a version, a wheel, git:REF or a python"
    )
    parser.add_argument("--baseline-packs", nargs="+", help="the baseline's packs (default: --packs)")
    parser.add_argument(
        "--baseline-env",
        default=Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "placewise-budgets",
        help="where baseline environments are made",
    )
    parser.add_argument("--rounds", type=int, default=3, help="--baseline: alternating rounds")
    parser.add_argument("--enforce", nargs="?", const="", default=None,
                        help="exit 1 when a budget fails (KEY,...: one of these)")  # fmt: skip
    args = parser.parse_args(argv)
    started = time.monotonic()
    if args.use_case == "uc1":
        procs = tuple(int(n) for n in args.processes.split(","))
        measure = lambda p: uc1(p, procs, args.points, args.against, args.passes)  # noqa: E731
    elif args.use_case == "uc3":
        measure = lambda p: uc3(p, against=args.against)  # noqa: E731
    elif args.use_case == "uc2":
        measure = lambda p: uc2(p, cap=args.cap)  # noqa: E731
    else:
        measure = lambda p: micro()  # noqa: E731
    if args.use_case != "micro" and not args.packs:
        parser.error(f"{args.use_case} needs --packs")
    if args.use_case == "micro" and args.baseline:
        parser.error("micro measures this process: no --baseline")
    baseline = baseline_python(args.baseline, args.baseline_env) if args.baseline else None
    if baseline and baseline[0]:
        report = side_by_side(measure, args.use_case, args.packs, args.baseline_packs or args.packs, baseline,
                              args.rounds)  # fmt: skip
    else:
        report = measure(args.packs)
        if baseline:
            report["baseline"] = {"version": None, "why": baseline[1]}
    report["seconds"] = round(time.monotonic() - started, 1)
    report["machine"] = os.uname().machine
    report.setdefault("cpu", _cpu_model())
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
