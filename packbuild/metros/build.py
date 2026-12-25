"""Write the world-metro pack: one polygon layer, `metros`, with its names table and name index."""

import json
import logging
import shutil
from pathlib import Path

import numpy as np

from placewise.constants.naming import METROS_LAYER
from placewise.packs import open_pack

from .. import lockfile
from ..layer import LayerData, write_pack
from ..name_specs import METRO
from ..names import build as build_names
from ..polygons import to_features
from ..projection import WORLD_MOLLWEIDE
from . import fua, links, official, terms

log = logging.getLogger(__name__)
PACK = "world-metro"
TOLERANCE_M = 400.0  # of the modelled outlines, whose cells are 1 km (as packbuild.towns)
NAMES_SOURCE = "placewise-names"
FIELDS = ("id", "name", "type", "country", "geonames", "method", "year", "source", "population")
UNKNOWN = -1  # a population the source doesn't give


def layer(archive, world, lists=(), packs=None):
    """(the `metros` LayerData, {id: (names region, entries)}), from the GHS-FUA file, the open world
    pack and the official lists; `packs(name)` opens a published pack."""
    cities = world["cities"]
    places = fua.cities(cities)
    countries = world["countries"]
    iso2 = dict(zip(countries.column("iso3"), countries.column("iso2"), strict=True))
    areas = [a for a in fua.read(archive, iso2) if a.country not in {d["country"] for d in lists}]
    modelled, _ = fua.name(areas, places)
    drawn = []
    for doc in lists:
        drawn += official.draw(doc, packs(doc["pack"])[doc["layer"]])
    official.link(drawn, places, lambda rows: links.shown_names(cities, rows))
    shown = links.shown_names(cities, [a.city for a in (*modelled, *drawn) if a.city >= 0])
    named = iter(shown)
    rows, features, table = [], [], {}
    outlines = to_features(((a.rings, _id(a, places)) for a in modelled), TOLERANCE_M, WORLD_MOLLWEIDE)
    for a, feature in zip(modelled, outlines, strict=True):
        region, city = next(named)
        texts = terms.names(city)
        rows.append((_id(a, places), texts[0][1], fua.TYPE, a.country, places.ids[a.city], fua.METHOD,
                     fua.YEAR, fua.SOURCE, a.people))  # fmt: skip
        features.append(feature)
        table[rows[-1][0]] = (region, _entries(texts, "local", NAMES_SOURCE))
    for m in drawn:
        region, city = next(named) if m.city >= 0 else (m.country, {"en": m.short_name})
        texts = [t for t in terms.names(city) if t[0].split("-")[0] != m.language.split("-")[0]]
        rows.append((m.id, m.name, m.type, m.country, places.ids[m.city] if m.city >= 0 else "", "",
                     m.year, m.source, UNKNOWN))  # fmt: skip
        features.append(m.feature)
        own = (m.language, m.name, "official", m.source)
        table[m.id] = (region, sorted([*_entries(texts, "local", NAMES_SOURCE), own]))
    columns = {f: [r[k] for r in rows] for k, f in enumerate(FIELDS)}
    columns["population"] = np.array(columns["population"], dtype=np.int32)
    types = {**dict.fromkeys(FIELDS, "str"), "population": "i4"}
    used = sorted({*columns["source"], "geonames"})
    data = LayerData(METROS_LAYER, "polygon", columns, tuple(used), features=features, types=types,
                     nulls={"population": UNKNOWN})  # fmt: skip
    return data, table


def _id(area, places):
    """The area's id: the file's number ("ghs-fua:1234"), which never moves with a name."""
    return f"{fua.SOURCE}:{area.number}"


def _entries(texts, kind, source):
    return [(tag, text, kind, source) for tag, text in sorted(texts)]


def write(out, version, archive, packs, lists=()):
    """`<out>/world-metro-<version>.pw`; `packs` is the folder of the release's packs (.pw)."""
    from ..pack3 import names as names3
    from ..pack3.convert import convert

    world = open_release(packs, "world")
    data, table = layer(archive, world, lists, lambda name: open_release(packs, name))
    index = build_names([data], METRO)
    covers = sorted(set(data.columns["country"]))
    about = {"kind": "metros", "covers": covers, "requires": ["world"]}
    folder = Path(out) / "schema2"
    shutil.rmtree(folder / f"{PACK}-{version}", ignore_errors=True)
    path = write_pack(folder, PACK, version, [data], names=index, about=about)
    lockfile.write_inputs(path, [{"source": fua.SOURCE, "file": Path(archive).name, "sha256": fua.SHA256}])
    target = Path(out) / f"{PACK}-{version}.pw"
    target.unlink(missing_ok=True)
    report = convert(path, target, level=19, threads=2, names=({METROS_LAYER: table}, names3.policy(), {}))
    target.with_suffix(".report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    log.info("%s: %d metro areas, %.1f MB", target.name, len(data.columns["id"]), target.stat().st_size / 1e6)
    return target


def open_release(packs, name):
    found = sorted(Path(packs).glob(f"{name}-2*.pw"))
    if len(found) != 1:
        raise FileNotFoundError(f"{packs}: {len(found)} {name} packs, not one")
    return open_pack(found[0])
