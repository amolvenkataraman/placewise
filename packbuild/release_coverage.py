"""`coverage-<version>.json`: the coverage report a data release carries, for the Sandbox's data views.

placewise-data's computed report (packbuild.coverage.report) is 3 MB of every key under every view.
This keeps what a page shows, already graded, about 150 KB:

    {"kind": "placewise-coverage", "schema": 1, "version", "computed",
     "names_version": the data the names shares were counted in, or null,
     "levels": [{"level", "label", "meaning"}],          the quality grades (grade.py)
     "extras": [...],                                    what a country can have beyond them
     "countries": {"CA": {"name", "population", "land_km2",
                          "level", "why", "extras": [indexes into the list above],
                          "depth": the deepest admin level answered for 90% of people (0 to 3),
                          "shares": {"admin1", "admin2", "admin3", "locality", "postal", "metro",
                                     "region", "park"}: the share of people each answers for,
                          "languages": the languages people there name places in, in order,
                          "names": {"admin1", "city", "town": [places, share named in one of those
                                    languages, share named in English]},
                          "english": [English, a source's romanisation, the build's romanisation,
                                      other Latin script, no Latin name]: all named features,
                          "opt_in": ["admin3"],   the levels only a share-alike pack answers; "depth"
                                    and "shares" count them (left out when there are none)
                          "gaps": [{"kind", "text", "packs"}]}},    what is known to be missing
     "views": {"CN": {"CN": {"population", "depth", "shares"}}},   those that differ from de facto
                                                                   (null: no such country)
     "languages": {"ja": names in the release's packs},
     "sources": {"geonames": {"retrieved", "updates", "review_by", "packs"}}}

Each source's dates are packbuild.freshness's: `retrieved` (its newest download, None for placewise's
own data), `edited` (placewise's own data only: its last commit in placewise-data), `reviewed` (when
its research record has one), `updates` (how often its upstream publishes) and `review_by`.

Countries are ISO 3166-1 alpha-2, or Natural Earth's code where it has none. A share that is 0 is left
out. `python -m packbuild.release_coverage` writes one by hand; packbuild.release puts it in every
release and lists it in index-v3.json under `files`, which older readers ignore.
"""

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from placewise.constants.countries.countries import COUNTRIES

from . import freshness
from .coverage import grade

KIND = "placewise-coverage"
SCHEMA = 1
LAYERS = ("admin1", "admin2", "admin3", "locality", "postal", "metro", "region", "park")
NAME_GROUPS = ("admin1", "city", "town")
ENGLISH = ("english", "source", "romanized", "latin", "missing")
_VERSION = re.compile(r"\d{4}\.\d{2}(?:\.\d+)?")
# the countries eur-parks covered in data 2026.11.1, the last release that had it
_EUR_PARKS = (
    "AL AT BA BE BG CH CY CZ DE DK EE ES FI FR GR HR HU IE IS IT LT LU LV ME MK MT NL NO PL PT RO RS SE "
    "SI SK XK"
)
EUR_PARKS_GAP = (
    "Park outlines are missing: the European Environment Agency's download service was down when this "
    "release was made. Only the parks known worldwide are here."
)


# and the units without an ISO code the reports count, as the README map names them
_NAMES = {
    **{c.alpha2: c.name for c in COUNTRIES},
    "XK": "Kosovo",
    "CYN": "Turkish Republic of Northern Cyprus",
    "SOL": "Somaliland",
    "KAS": "Siachen Glacier",
}


def file_name(version):
    return f"coverage-{version}.json"


def _shares(share):
    return {n: round(v, 4) for n in LAYERS if (v := (share or {}).get(f"{n}:*") or 0.0) > 0}


def _names(names, code):
    """{group: [places, share with a name in a local language, share with one in English]}."""
    coverage = (names or {}).get("shipped", {}).get("feature_coverage", {})
    groups = coverage.get("countries", {}).get(code, {})
    at = {c: i for i, c in enumerate(coverage.get("columns", ()))}
    out = {}
    for group in NAME_GROUPS:
        row = groups.get(group)
        if row and row[at["features"]]:
            n = row[at["features"]]
            out[group] = [n, round(row[at["local"]] / n, 4), round(row[at["en"]] / n, 4)]
    return out


# the layers that answer each level, by the names the country packs give them
_LEVEL_LAYERS = {"admin2": {"admin2", "cd", "counties", "districts"}, "admin3": {"admin3", "csd", "villages"}}


def _admin_layers(entry):
    layers = set(entry.get("layers") or {})
    return {level for level, names in _LEVEL_LAYERS.items() if names & layers}


def _opt_in(code, packs):
    """The admin levels only share-alike packs answer in a country: nobody has them by default."""
    levels = {True: set(), False: set()}
    for entry in packs.values():
        if code in (entry.get("covers") or ()):
            levels[bool(entry.get("share_alike"))] |= _admin_layers(entry)
    return sorted(levels[True] - levels[False])


def _gaps(code, entry, g, depth, packs):
    """What is known to be missing in a country, worst first."""
    gaps = []
    if entry.get("population_share") is None:
        gaps.append({"kind": "unmeasured", "text": "Too small for the population grid, so not measured."})
        return gaps
    share_alike = {n: e for n, e in packs.items() if e.get("share_alike") and code in e.get("covers", ())}
    if share_alike:
        levels = sorted(set().union(*map(_admin_layers, share_alike.values())))
        what = " and ".join(
            {"admin2": "counties or districts", "admin3": "municipalities"}[n] for n in levels
        )
        gaps.append(
            {
                "kind": "share_alike",
                "packs": sorted(share_alike),
                "text": f"More detail ({what or 'more places'}) is only in an OpenStreetMap pack. Its "
                "licence is share-alike, so it is off unless you opt in (data.share_alike).",
            }
        )
    elif depth < 2:
        gaps.append({"kind": "depth", "text": "Nothing below states or provinces: no counties or districts."})
    if g.level and g.level < 4 and g.why:
        gaps.append({"kind": "accuracy", "text": g.why[:1].upper() + g.why[1:] + "."})
    if "eur-parks" not in packs and code in _EUR_PARKS.split():
        gaps.append({"kind": "parks", "text": EUR_PARKS_GAP})
    return gaps


def build(computed, packs, names=None, policy=None, lock=(), data=None):
    """The compact report. `computed`: placewise-data's coverage/computed/<version>.json; `packs`:
    index-v3.json's packs; `names`: its coverage/names/<version>.json; `policy`: its language policy
    (datasets/languages/world.json); `lock`: sources.lock.json's entries; `data`: the checkout, for
    the sources' research records and edits (None: no cadences, and no dates of placewise's own)."""
    views = computed["worldviews"]
    tags = {c: e["languages"] for c, e in ((policy or {}).get("countries") or {}).items()}
    tags = tags or (names or {}).get("local_languages", {}).get("languages", {})
    countries = {}
    for code, entry in sorted(views["de_facto"]["countries"].items()):
        if code == "-":  # the cells no country claims
            continue
        g = grade.grade(computed, code)
        depth = grade.admin_depth(entry.get("population_share"))
        out = {
            "name": _NAMES.get(code, code),
            "population": round(entry.get("population") or 0),
            "land_km2": round(entry.get("land_km2") or 0),
            "level": g.level,
            "why": g.why,
            "extras": [grade.EXTRAS.index(x) for x in g.extras],
            "depth": depth,
            "shares": _shares(entry.get("population_share")),
            "languages": list(tags.get(code, ())),
            "names": _names(names, code),
            "gaps": _gaps(code, entry, g, depth, packs),
        }
        opt_in = _opt_in(code, packs)
        if opt_in:
            out["opt_in"] = opt_in
        english = computed.get("english_names", {}).get("countries", {}).get(code, {}).get("features")
        if english:
            out["english"] = [english[c] for c in ENGLISH]
        countries[code] = out
    return {
        "kind": KIND,
        "schema": SCHEMA,
        "version": computed["data_version"],
        "computed": computed.get("computed"),
        "names_version": names["data_version"] if names else None,
        "levels": [
            {"level": n, "label": grade.LABELS[n], "meaning": grade.MEANINGS[n]} for n in grade.LEVELS
        ],
        "extras": list(grade.EXTRAS),
        "countries": countries,
        "views": {v: _view(doc) for v, doc in sorted(views.items()) if v != "de_facto"},
        "languages": _languages(packs),
        "sources": _sources(packs, lock, data),
    }


def _view(doc):
    out = {}
    for code, entry in sorted(doc["countries"].items()):
        if code == "-":
            continue
        if entry is None:  # a country this view doesn't have
            out[code] = None
        else:
            share = entry.get("population_share")
            out[code] = {
                "population": round(entry.get("population") or 0),
                "depth": grade.admin_depth(share),
                "shares": _shares(share),
            }
    return out


def _languages(packs):
    count = defaultdict(int)
    for entry in packs.values():
        for tag, n in (entry.get("languages") or {}).items():
            if tag != "und":  # names whose language isn't known
                count[tag] += n
    return dict(sorted(count.items()))


def _sources(packs, lock, data):
    """Each source the packs cite: its dates (packbuild.freshness; `data`, the placewise-data checkout,
    gives the research records and placewise's own data's edits), and the packs it is in."""
    used = defaultdict(list)
    for name, entry in sorted(packs.items()):
        if entry.get("kind") != "names":  # there are 200: their sources are the names tables' four
            for source in entry.get("sources", ()):
                used[source].append(name)
    dated = freshness.dates(data, sorted(used), lock)
    return {s: {**dated[s], "packs": p} for s, p in sorted(used.items())}


def dumps(doc):
    return (json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode()


def computed_path(data, version):
    """Where placewise-data keeps its computed coverage report of data `version`."""
    return Path(data) / "coverage" / "computed" / f"{version}.json"


def from_data(data, version, packs, lock=None):
    """build() from a placewise-data checkout at `data`, or None when it holds no computed report of
    data `version`. The names report is that version's, else the newest before it."""
    data = Path(data)
    computed = computed_path(data, version)
    if not computed.is_file():
        return None

    def order(text):
        return tuple(map(int, text.split(".")))

    folder = data / "coverage" / "names"
    found = [p for p in folder.glob("*.json") if _VERSION.fullmatch(p.stem)] if folder.is_dir() else []
    found = [p for p in found if order(p.stem) <= order(version)]
    names = _read(max(found, key=lambda p: order(p.stem))) if found else None
    policy = data / "datasets" / "languages" / "world.json"
    lock = lock if lock is not None else data / "sources.lock.json"
    return build(
        _read(computed),
        packs,
        names,
        _read(policy) if policy.is_file() else None,
        _read(lock)["inputs"] if Path(lock).is_file() else (),
        data,
    )


def add_to(index, data, lock=None):
    """The compact report of the release `index` (index-v3.json's document, gaining its `files` entry)
    as (file name, bytes); None when `data` holds no computed report of its version."""
    doc = from_data(data, index["version"], index["packs"], lock)
    if doc is None:
        return None
    body, name = dumps(doc), file_name(index["version"])
    index["files"] = {
        name: {"url": name, "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body)}
    }
    return name, body


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    from . import datasets

    parser = argparse.ArgumentParser(
        prog="python -m packbuild.release_coverage",
        description="Write coverage-<version>.json, the compact report of a release.",
    )
    parser.add_argument("index", type=Path, help="the release's index-v3.json")
    parser.add_argument("--data", type=Path, help="placewise-data checkout (default: the datasets folder's)")
    parser.add_argument("--out", type=Path, help="the folder to write it to (default: the index's)")
    args = parser.parse_args(argv)
    made = add_to(_read(args.index), args.data or datasets.root().parent)
    if made is None:
        parser.error("placewise-data has no computed coverage report of this release's version")
    name, body = made
    path = (args.out or args.index.parent) / name
    path.write_bytes(body)
    print(f"{path}: {len(body):,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
