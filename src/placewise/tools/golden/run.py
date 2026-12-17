"""Answering the corpus's queries over a set of packs, in worker processes.

Every worker opens its own Geocoder over the same packs, with default settings and the shipped
override rules only (no user configuration, no local overrides file), so the answers are what a
fresh install gives. Work goes out in chunks and comes back in order, so the corpus's bytes don't
depend on the number of workers.
"""

import multiprocessing
import os
import re
import sys
import time
from pathlib import Path

from placewise import __version__
from placewise.tools.golden import corpus

# constants.packs.SHARE_ALIKE_SUFFIX, spelled out: CI runs this tool over the base commit's package
# too, which may predate it (and data.share_alike)
_SA = "-sa"

LOOKUP_CHUNK = 2000  # points per lookup_many call
SINGLE_CHUNK = 250  # points per task of single lookups
SEARCH_CHUNK = 50  # queries per task of find / suggest
SEARCH_LIMIT = 10

_GEOCODER = None


# CI runs this tool against the base commit's package too, so it uses no placewise module newer
# than the tool itself: the pack naming rules are restated here
PACK_FILE_SUFFIX = ".pw"  # a schema-3 pack (docs/pack-format.md)
_PACK = re.compile(r"([a-z0-9][a-z0-9-]*?)-(\d{4}\.\d{2}(?:\.\d+)?)")


def parse_pack(path):
    """(name, version) of a pack directory (with a pack.json) or `.pw` file; None for anything else."""
    path = Path(path)
    if path.name.endswith(PACK_FILE_SUFFIX):
        stem = path.name[: -len(PACK_FILE_SUFFIX)] if path.is_file() else ""
    else:
        stem = path.name if (path / "pack.json").is_file() else ""
    match = _PACK.fullmatch(stem)
    return (match.group(1), match.group(2)) if match else None


def _version_key(version):
    return tuple(int(part) for part in version.split("."))


def pack_dirs(root, share_alike=False):
    """The newest pack of each name in `root` (`<name>-<version>` directories or `.pw` files; a
    `.pw` over a directory of the same version), the world pack first and the rest by name (the
    order a Geocoder reads them in). Share-alike (`-sa`) packs only with `share_alike` (the run's
    `--share-alike`: data.share_alike is opt-in)."""
    newest = {}
    children = sorted(Path(root).iterdir(), key=lambda p: (p.name.endswith(PACK_FILE_SUFFIX), p.name))
    for path in children:
        parsed = parse_pack(path)
        if parsed and (share_alike or not parsed[0].endswith(_SA)):
            name, version = parsed
            if name not in newest or _version_key(version) >= _version_key(newest[name][0]):
                newest[name] = (version, path)
    if "world" not in newest:
        raise FileNotFoundError(f"no world pack in {root}")
    return [newest["world"][1], *(newest[n][1] for n in sorted(newest) if n != "world")]


def data_version(packs):
    from placewise.packs import open_pack

    return "+".join(f"{p.name}-{p.version}" for p in (open_pack(path) for path in packs))


def tasks_of(plan):
    """Split a plan's entries ((op, set, params, items)) into worker-sized tasks, in order."""
    for op, name, params, items in plan:
        size = {"lookup_many": LOOKUP_CHUNK, "lookup": SINGLE_CHUNK}.get(op, SEARCH_CHUNK)
        for start in range(0, len(items), size):
            yield op, name, params, items[start : start + size]


def answer(packs, plan, out, header, workers=1, progress=True, share_alike=False):
    """Answer every query of `plan` over `packs` and write the corpus to `out`; `share_alike` sets
    data.share_alike (needed for any `-sa` pack in `packs`)."""
    tasks = list(tasks_of(plan))
    total = sum(len(t[3]) for t in tasks)
    started, done, shown = time.monotonic(), 0, 0.0
    with corpus.Writer(out, header) as writer:
        for lines in _map(packs, tasks, workers, share_alike):
            for line in lines:
                writer.write_line(line)
            done += len(lines)
            now = time.monotonic()
            if progress and (now - shown >= 10 or done == total):
                shown = now
                rate = done / max(now - started, 1e-9)
                print(f"  {done:,}/{total:,} queries, {rate:,.0f}/s", file=sys.stderr, flush=True)
    return done, time.monotonic() - started


def _map(packs, tasks, workers, share_alike=False):
    if workers <= 1:
        _init(packs, share_alike)
        yield from map(_run, tasks)
        return
    method = "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"
    with multiprocessing.get_context(method).Pool(workers, _init, (packs, share_alike)) as pool:
        yield from pool.imap(_run, tasks, chunksize=1)


def _init(packs, share_alike=False):
    global _GEOCODER
    import warnings

    from placewise.engine import Geocoder
    from placewise.model import Settings
    from placewise.overrides import load_overrides

    warnings.simplefilter("ignore")  # views a pack lacks warn once per process; the answers record it
    settings = Settings()
    if share_alike:  # only then, so the tool still runs over a package without data.share_alike
        from placewise.model import DataSettings

        settings = Settings(data=DataSettings(share_alike=True))
    overrides = load_overrides(local_path=False, settings=settings)
    _GEOCODER = Geocoder(packs=[str(p) for p in packs], settings=settings, overrides=overrides)


def _run(task):
    op, name, params, items = task
    geo = _GEOCODER
    if op in ("find", "suggest"):
        return [_search(geo, op, name, text, options) for text, options in items]
    queries = [{"op": op, "set": name, "lat": lat, "lon": lon, **params} for lat, lon in items]
    kwargs = {"worldview": params.get("worldview"), "near": params.get("near", True)}
    try:
        if op == "lookup":
            results = [_safe(geo.lookup, lat, lon, **kwargs) for lat, lon in items]
        else:
            lats, lons = [p[0] for p in items], [p[1] for p in items]
            results = list(geo.lookup_many(lats, lons, **kwargs))
    except Exception:  # a batch that fails is answered point by point, so the error is placed
        results = [_safe(geo.lookup, lat, lon, **kwargs) for lat, lon in items]
    return [corpus.record_line(q, _result(r, geo)) for q, r in zip(queries, results, strict=True)]


def _safe(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except Exception as e:
        return e


def _result(result, geo):
    if isinstance(result, Exception):
        return {"error": f"{type(result).__name__}: {result}"}
    found = _without_names(result.to_dict())
    if found.get("data_version") == geo.data_version:
        del found["data_version"]  # the header's
    return found


def _without_names(doc):
    """`doc` with every Place's `names` list left out (name and name_en stay): every name of every
    place would multiply the corpus's size, and the resolved names say what changed."""
    if isinstance(doc, dict):
        return {k: _without_names(v) for k, v in doc.items() if not (k == "names" and isinstance(v, list))}
    if isinstance(doc, list):
        return [_without_names(v) for v in doc]
    return doc


def _search(geo, op, name, text, options):
    query = {"op": op, "set": name, "text": text, "options": options}
    kwargs = dict(options)
    if "near" in kwargs:
        kwargs["near"] = tuple(kwargs["near"])
    if op == "suggest":
        kwargs["prefix"] = True  # suggest is find(prefix=True); a case's own prefix option aside
    found = _safe(geo.find, text, limit=SEARCH_LIMIT, **kwargs)
    if isinstance(found, Exception):
        return corpus.record_line(query, {"error": f"{type(found).__name__}: {found}"})
    return corpus.record_line(query, [_without_names(entity.to_dict()) for entity in found])


def default_workers():
    """One per CPU, at most 8: each worker holds its own Geocoder (2 to 3 GB with every pack)."""
    return max(1, min(os.cpu_count() or 1, 8))


def header(packs, plan, args):
    sets = {}
    for _op, name, _params, items in plan:
        sets[name] = sets.get(name, 0) + len(items)
    return {
        "placewise": __version__,
        "data_version": data_version(packs),
        "packs": [
            Path(p).name.removesuffix(PACK_FILE_SUFFIX) for p in packs
        ],  # one name per pack, either form
        "sets": sets,
        "queries": sum(sets.values()),
        "args": args,
    }
