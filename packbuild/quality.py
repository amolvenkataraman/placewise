"""Questions asked of a finished release, through the engine, before anyone can download it.

    uv run python -m packbuild.quality RELEASE --names NAMES.tsv.gz --previous INDEX [--data DIR]

The other checks of a release (packbuild.release_checks) read its files. These ask it what it
answers, because a name can be in every file and still be missing from every answer. Each check is
here because a release once had what it finds (placewise-data's data bug process), and runs
over the whole release, not over the place that was reported:

- `names`: a place the names table names in a language answers with one of those names in it. Data
  2026.12 named Lake Ontario, the Sea of Japan, the Persian Gulf and the Gulf of Mexico in English
  only, whatever the language.
- `local-name`: a city of LOCAL_NAME_POPULATION or more, or a capital, where people write in
  another script has a name in it. Hong Kong's Central was "Victoria", in English alone.
- `uninhabited`: a disputed area no city of the world pack lies in is decided by a record of its own,
  not by the one that takes whatever no other record covers. Nine islands were never looked at.
- `areas`: at a point inside each disputed area, the de facto answer is the holder areas.json
  records, and each of its views answers that view's country. Bassas da India answered TF in
  2026.12.1 although record 0069 gives it no country.
- `search`: the name a lookup inside each disputed area gives it finds a place in the area, or the
  place the area is part of. Rockall,
  Hans Island, the Golan Heights and Bassas da India found nothing of theirs in 2026.12.1: the
  `worldviews` layer had no names in the search index, so only an area with a namesake inside was found.
- `label`: an answer that names anything has a label, and no place is named by its id. Scarborough
  Shoal's was empty; Bird Island's admin 1 was called "ne:VEN+99?".
- `retired`: every id a table of retired ids (packbuild/ind/retired.json) redirects in this release
  answers `get()` with its successor, saying it was redirected, or is not found, saying why. Data
  2026.12.1 dropped India's `lgd:` ids, and `get("lgd:state:29")` found nothing.
- `ids`: get() answers every feature's id, of every layer of every pack, with that feature. get()
  finds a place only through the search index, and data 2026.12.1 left ids out of it: the
  `worldviews` layer, admin 1 units with Natural Earth's placeholder codes, and India's PIN-area
  pieces flagged `india_view_only`, so the postal id a lookup in Gilgit gives in India's view,
  `pin:194401#india-view`, found nothing.
- `missing`: a pack, layer or language of the previous release is in this one. `eur-parks` went
  without notice in the release notes.
- `fewer`: no layer lost more than FEWER_SHARE of its features, and no pack that share of
  a language's names, since the previous release.

A finding is fixed, or listed in placewise-data's known-gaps.pkl with the reason it stays (`excuses`:
check -> keys, which may have wildcards). One that is neither refuses the release, and so does a
listed key that no longer finds anything: the list says what is true of this release.
"""

import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from fnmatch import fnmatchcase
from pathlib import Path
from typing import NamedTuple

import numpy as np

from placewise.constants.store import PACK_FILE_SUFFIX
from placewise.engine import Geocoder

from . import languages
from .ind import retired
from .osm.extract import representative_point

KNOWN_GAPS = "known-gaps.json"
LANGUAGES = ("ar", "fr", "ja", "ko", "ru", "zh-Hans")  # five scripts, with names for most places
POLYGON_LAYERS = (
    "world/countries", "world/admin1", "world/worldviews", "world-water/marine", "world-water/lakes",
)  # fmt: skip
SHOWN_KINDS = ("local", "official", "transliteration")  # the rest are for search only
LOCAL_NAME_POPULATION = 100_000
CAPITALS = ("PPLC", "PPLA")  # GeoNames: a country's, a first-level division's
# main languages not written in Latin letters (BCP-47 language subtags)
OTHER_SCRIPTS = frozenset(
    ("am", "ar", "be", "bg", "bn", "bo", "ckb", "dv", "dz", "el", "fa", "he", "hi", "hy", "ja", "ka", "kk",
     "km", "kn", "ko", "ky", "lo", "mk", "ml", "mn", "mr", "my", "ne", "or", "pa", "ps", "ru", "si", "ta",
     "te", "tg", "th", "ti", "ug", "uk", "ur", "zh")
)  # fmt: skip
CATCH_ALL_DECISION = "0049"  # "The other disputed areas (no entry of their own)"
FEWER_SHARE = 0.02
SEARCH_LIMIT = 10
DERIVED_PACKS = ("world-admin-",)  # the world pack's own features again


class Finding(NamedTuple):
    check: str
    key: str  # what it is about: a place's id, a pack, `pack/layer`
    text: str


def read_names(path, tags):
    """{place id: {tag: its names}} that may be shown, of the names table (packbuild.localnames
    tables), for the languages `tags`."""
    out = defaultdict(lambda: defaultdict(set))
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if row["tag"] in tags and row["kind"] in SHOWN_KINDS:
                out[row["id"]][row["tag"]].add(row["text"])
    return out


def _places(result):
    """(place, field) of every Place in a Result."""
    for field in ("country", "admin1", "admin2", "city", "locality", "sublocality"):
        if (p := getattr(result, field)) is not None:
            yield p, field
    for n in (*result.near, *((result.water,) if result.water else ())):
        yield n.place, "near"
    for p in (*result.regions, *result.within):
        yield p, "within"


def points_of(geo):
    """(lat, lon) inside every country, admin 1, disputed area, sea and lake."""
    out = []
    for key in POLYGON_LAYERS:
        if (layer := geo.layers.layer(key)) is not None:
            out += [p for row in range(layer.count) if (p := _inside(layer, row))]
    return np.array(out, dtype=float).reshape(-1, 2)


def _inside(layer, row):
    """(lat, lon) in the feature's largest ring, None where that is a hole."""
    polygons = [[np.asarray(r, dtype=float)[:, ::-1] for r in o.rings] for o in layer.feature(row).outlines]
    if not polygons:
        return None
    lon, lat = representative_point(polygons)
    return (lat, lon) if layer.contains(lat, lon, row) else None


def check_names(geo, points, names, tags):
    """`names`: what the engine answers at `points`, language by language, against the table."""
    found = {}
    for tag in tags:
        for r in geo.lookup_many(points[:, 0], points[:, 1], languages=[tag]):
            for place, field in _places(r):
                want = names.get(place.id, {}).get(tag)
                if want and place.name not in want:
                    text = f"{place.name!r} in {tag} as {field}; the table has {sorted(want)[0]!r}"
                    found.setdefault(place.id, text)
    return [Finding("names", k, v) for k, v in sorted(found.items())]


def check_labels(geo, points):
    """`label`: no empty label where the answer names something, and no place named by its id."""
    out = []
    for r in geo.lookup_many(points[:, 0], points[:, 1]):
        if not r.label and (r.disputed or any(True for _ in _places(r))):
            name = r.disputed.name if r.disputed else next(_places(r))[0].name
            out.append(Finding("label", name, f"no label at a point in {name}"))
        out += [Finding("label", p.id, f"named by its id as {f}") for p, f in _places(r) if p.name == p.id]
    return sorted(set(out))


def _latin(text):
    return all(not c.isalpha() or ord(c) < 0x250 or 0x1E00 <= ord(c) < 0x1F00 for c in text)


def check_local_names(geo, languages_of):
    """`local-name`: `languages_of(country, admin1 id)` gives the languages there, first the main one
    (Oromia writes in Latin letters, Ethiopia's first language doesn't)."""
    layer = geo.layers.layer("world/cities")
    column = layer.column
    ids, country, code = column("id"), column("country"), column("feature_code")
    population = np.nan_to_num(np.asarray(column("population"), dtype=float))
    rows = np.array(
        [i for i in range(layer.count) if population[i] >= LOCAL_NAME_POPULATION or code[i] in CAPITALS]
    )
    at = geo.lookup_many(np.asarray(layer.lat)[rows], np.asarray(layer.lon)[rows])
    rows = [
        int(i) for i, r in zip(rows, at, strict=True)
        if _main(languages_of(country[i], r.admin1.id if r.admin1 else None)) in OTHER_SCRIPTS
    ]  # fmt: skip
    places = geo.layers.places([("world/cities", i, "", None) for i in rows], geo.names.prefs())
    return [
        Finding("local-name", ids[i], f"{p.name!r} ({country[i]}, {int(population[i]):,} people)")
        for i, p in zip(rows, places, strict=True)
        if _latin(p.name)
    ]


def _main(languages):
    return languages[0].split("-")[0] if languages else "en"


def check_uninhabited(geo, areas):
    """`uninhabited`: `areas` as placewise-data datasets/worldviews/areas.json has them."""
    areas_layer = geo.layers.layer("world/worldviews")
    ids = areas_layer.column("id")
    cities = geo.layers.layer("world/cities")
    peopled = {ids[i] for i in np.unique(areas_layer.query(cities.lat, cities.lon)) if i >= 0}
    return [
        Finding("uninhabited", i, f"{areas[i]['ne_name']}: decided only by {areas[i]['decision']}")
        for i in sorted(set(ids) & set(areas))
        if i not in peopled and areas[i]["decision"] == CATCH_ALL_DECISION and areas[i].get("disputed", True)
    ]


def check_areas(geo, areas):
    """`areas`: at a point inside each disputed area, the de facto answer is its holder (none where
    it has none) and each view areas.json gives answers that view's country."""
    layer = geo.layers.layer("world/worldviews")
    ids, out = layer.column("id"), []
    for row in range(layer.count):
        area = areas.get(ids[row])
        if area is None or (point := _inside(layer, row)) is None:
            continue
        want = {None: area["holder"]} | {v: e["country"] for v, e in area["views"].items()}
        for view, country in want.items():
            r = geo.lookup(*point, **({"worldview": view} if view else {}))
            got = r.cc or (r.country.id if r.country else None)  # "ne:SOL": no ISO code
            if got != country:
                said = f"in {view}'s view" if view else "de facto"
                out.append(Finding("areas", ids[row], f"{area['ne_name']}: {got} {said}, {country} recorded"))
    return out


def check_search(geo):
    """`search`: the name a lookup inside each disputed area gives it finds a place in that area, or
    one the area is part of ("Belize" finds Belize, of which Guatemala claims the south)."""
    layer = geo.layers.layer("world/worldviews")
    ids, out = layer.column("id"), []
    for row in range(layer.count):
        if (point := _inside(layer, row)) is None or (disputed := geo.lookup(*point).disputed) is None:
            continue
        found = geo.find(disputed.name, limit=SEARCH_LIMIT, geometry=True)
        if not any(layer.contains(e.point.lat, e.point.lon, row) or e.contains(*point) for e in found):
            first = f"{found[0].place.name!r} first" if found else "nothing"
            out.append(Finding("search", ids[row], f"{disputed.name!r} finds {first}, nothing in the area"))
    return out


def check_retired(geo, version, tables):
    """`retired`: each table whose window holds `version` (its `release` up to its `until`): every
    id it retires answers get() with its successor and `redirected_from`, or KeyError saying it has
    none."""
    out, now = [], retired.version_key(version)
    for table in tables:
        if not retired.version_key(table["release"]) <= now <= retired.version_key(table["until"]):
            continue
        for e in table["entries"]:
            try:
                got = geo.get(e["id"])
            except KeyError as err:
                if e["to"] is not None or "no successor" not in str(err):
                    out.append(
                        Finding("retired", e["id"], f"not found, not {e['to'] or 'retired with none'}")
                    )
                continue
            if (got.place.id, got.redirected_from) != (e["to"], e["id"]):
                out.append(Finding("retired", e["id"], f"answers {got.place.id}, not {e['to']} redirected"))
    return out


def holds_of(geo):
    """holds(ident): whether the compiled search finds a place with id `ident`, as get() does, without
    building its Entity (a tenth of the time, over every feature of a release)."""
    search = geo.search

    def holds(ident):
        _, found, _ = search.core.get(ident, search.host)
        return isinstance(found, dict) and len(found["groups"]) > 0

    return holds


def check_ids(geo, holds=None):
    """`ids`: get() answers every feature's id, of every layer of every pack, with that feature. An id
    the search holds is not asked again; one it doesn't, or one get() would read differently (with
    space around it), is asked of get() itself, and is a finding unless it answers that id."""
    holds, out = holds or holds_of(geo), []
    for pack in geo.packs:
        for layer in pack:
            for ident in layer.column("id").tolist():
                if ident == ident.strip() and holds(ident):
                    continue
                try:
                    got = geo.get(ident).place.id
                except KeyError:
                    got = None
                if got != ident:
                    said = f"answers {got}" if got else "finds nothing"
                    out.append(Finding("ids", ident, f"{pack.name}/{layer.name}: get() {said}"))
    return out


def check_against(index, previous):
    """`missing` and `fewer`: this release's index-v3.json (or index.json) against the last one's."""
    out = []
    now, before = index["packs"], previous["packs"]
    layers, old_layers = _layers(now), _layers(before)
    for name in sorted(set(before) - set(now)):
        # a pack split or merged by the planner is no loss while its layers are still somewhere
        if lost := sorted(k for k in before[name].get("layers") or [name] if k not in layers):
            out.append(Finding("missing", name, f"the pack is gone, and with it {', '.join(lost)}"))
    for layer in sorted(set(layers) & set(old_layers)):
        if layers[layer] < old_layers[layer] * (1 - FEWER_SHARE):
            text = f"{layers[layer]:,} features, {old_layers[layer]:,} before"
            out.append(Finding("fewer", layer, text))
    spoken, old_spoken = _languages(now), _languages(before)
    for tag, n in sorted(old_spoken.items()):
        if spoken.get(tag, 0) < n * (1 - FEWER_SHARE):
            check = "fewer" if tag in spoken else "missing"
            out.append(Finding(check, f"names:{tag}", f"{spoken.get(tag, 0):,} names, {n:,} before"))
    return out


def _layers(packs):
    total = defaultdict(int)
    for p in packs.values():
        layers = p.get("layers") or {}
        for k, n in layers.items() if isinstance(layers, dict) else ((k, 1) for k in layers):
            total[k] += n
    return total


def _languages(packs):
    total = defaultdict(int)
    for p in packs.values():
        languages = p.get("languages") or {}
        if isinstance(languages, dict):
            for tag, n in languages.items():
                total[tag] += n
    return total


def unlisted(findings, excuses):
    """(the findings no excuse covers, the excuses that cover nothing)."""
    used, left = set(), []
    for f in findings:
        hits = [(f.check, pattern) for pattern in excuses.get(f.check, ()) if fnmatchcase(f.key, pattern)]
        used.update(hits)
        if not hits:
            left.append(f)
    stale = [(c, p) for c, patterns in excuses.items() for p in patterns if (c, p) not in used]
    return left, stale


def run(release, names, data, previous, unchanged=()):
    """Every finding over the release directory `release`, with `unchanged`: the `.pw` files of the
    packs it lists again from earlier releases, which it doesn't hold."""
    release, data = Path(release), Path(data)
    index = json.loads((release / "index-v3.json").read_text(encoding="utf-8"))
    packs = sorted(
        p for p in [*release.glob(f"*{PACK_FILE_SUFFIX}"), *map(Path, unchanged)]
        if not p.name.startswith(DERIVED_PACKS) and "-sa-" not in p.name
    )  # fmt: skip
    geo = Geocoder(packs=packs)
    folder = data / "datasets"
    areas = json.loads((folder / "worldviews" / "areas.json").read_text(encoding="utf-8"))["areas"]
    points = points_of(geo)
    table = read_names(names, set(LANGUAGES))
    return [
        *check_names(geo, points, table, LANGUAGES),
        *check_local_names(geo, languages_in(folder / "languages")),
        *check_uninhabited(geo, areas),
        *check_areas(geo, areas),
        *check_search(geo),
        *check_labels(geo, points),
        *check_retired(geo, index["version"], [retired.load()]),
        *check_ids(geo),
        *check_against(index, json.loads(Path(previous).read_text(encoding="utf-8"))),
    ]


def languages_in(folder):
    """languages_of(country, admin1 id) of placewise-data's datasets/languages."""
    countries = languages.load("world", folder)["countries"]
    subdivisions = {
        ident: entry["languages"]
        for doc in languages.load_countries(folder).values()
        for ident, entry in doc.get("subdivisions", {}).items()
    }
    return lambda country, admin1: subdivisions.get(admin1) or countries.get(country, {}).get("languages", [])


def load_excuses(data):
    """{check: {key pattern: gap id}} of placewise-data's known gaps."""
    out = defaultdict(dict)
    for gap in json.loads((Path(data) / KNOWN_GAPS).read_text(encoding="utf-8"))["gaps"]:
        for check, keys in gap.get("excuses", {}).items():
            out[check].update(dict.fromkeys(keys, gap["id"]))
    return out


def problems(release, names, data, previous, unchanged=()):
    """What refuses the release: findings nobody listed, and listed ones that are gone."""
    left, stale = unlisted(run(release, names, data, previous, unchanged), load_excuses(data))
    return [
        *(f"{f.check}: {f.key}: {f.text}" for f in left),
        *(f"{KNOWN_GAPS} excuses {check} {key!r}, which this release doesn't have" for check, key in stale),
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.quality", description=__doc__.split("\n")[0])
    parser.add_argument("release", type=Path, help="the release directory (packbuild.release --out)")
    parser.add_argument("--names", type=Path, required=True, help="the build's names-<version>.tsv.gz")
    parser.add_argument("--previous", type=Path, required=True, help="the last release's index file")
    parser.add_argument(
        "--data", type=Path, default=Path("../placewise-data"), help="a placewise-data checkout"
    )
    parser.add_argument("--all", action="store_true", help="print the listed findings too")
    args = parser.parse_args(argv)
    if args.all:
        for f in run(args.release, args.names, args.data, args.previous):
            print(f"{f.check}\t{f.key}\t{f.text}")
        return 0
    found = problems(args.release, args.names, args.data, args.previous)
    print("\n".join(found) or "quality: ok")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
