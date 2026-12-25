"""A record's layer as `Level`: its units with clean names, their simplified outlines, and which
unit holds a point (placewise's own containment, over a pack built in the cache)."""

import dataclasses
import hashlib
import json
import logging
import pickle
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA3

from ...admin2.packs import tag_field
from ...layer import LayerData
from .. import record as rec
from ..naming.names import Cleaner, bare, key
from . import files, geometry

log = logging.getLogger(__name__)
ENGINE_KEYS = ("municipal", "geonames", "city_geonames", "city_unit", "town_names")
CODE_VERSION = 1  # of the cached outlines: raise it when geometry.features changes


@dataclass
class Unit:
    id: str
    name: str  # as shown
    names: dict  # BCP-47 tag -> clean name
    published: tuple  # the names as published that differ from the clean ones
    attributes: dict  # the source's columns the rules read
    type: str = ""
    municipal: bool = True
    geonames: str = ""
    city_geonames: str = ""
    city_unit: str = ""  # the city as another layer's unit, where GeoNames has none
    city_name: str = ""
    city_keys: frozenset = field(default=frozenset())
    town_names: bool = False  # an answer shows the unit's names before the linked town's
    keys: frozenset = field(default=frozenset())  # its names' comparison keys
    bare: tuple = ()  # the tags whose name was only the shown one without its accents: left out


@dataclass
class Level:
    name: str  # "admin3"
    iso3: str
    source: str
    units: list
    layer: object  # the open placewise layer holding them
    row_unit: np.ndarray  # per row of `layer`, its unit's number, or -1
    feats: list | None = None  # placewise Features, in the units' order (None: a published pack's)
    dropped: dict = field(default_factory=dict)  # why -> how many units a filter left out

    def every(self, lat, lon):
        """(point numbers, unit numbers) of every unit holding each point."""
        pts, rows = self.layer.query_every(np.asarray(lat), np.asarray(lon))
        units = self.row_unit[np.asarray(rows)]
        ours = units >= 0
        return np.asarray(pts)[ours], units[ours]

    def locate(self, lat, lon):
        """Per point, the first unit holding it, or -1."""
        pts, units = self.every(lat, lon)
        out = np.full(len(lat), -1, dtype=np.int64)
        first = np.unique(pts, return_index=True)
        out[first[0]] = units[first[1]]
        return out


def load(doc, name, cache, packs, tolerance_m=geometry.TOLERANCE_M):
    """The Level of a record's layer `name`."""
    spec = doc["layers"][name]
    if spec["format"] == rec.PACK:
        return _from_pack(doc, name, packs)
    rules, parents = doc.get("filter", {}), []
    for r in (*rules.get("drop", ()), *rules.get("not_municipal", ())):
        parents.append(r["column"])
    lands = doc.get("clean", {}).get("show_tags", ())  # a country whose regions speak apart
    parents += [r["column"] for r in lands]
    for r in doc.get("rollups", ()):
        parents += [r["where"]["column"]] if "where" in r else [r[c] for c in ("by", "name") if c in r]
    known = [c for c in dict.fromkeys(parents) if _belongs(c, name, doc)]
    table = files.read(spec, cache, files.wanted(spec, known))
    units, polys, dropped = [], [], {}
    clean, tag = Cleaner(doc.get("clean", {})), doc.get("clean", {}).get("show_tag", "en")
    seen = {}
    for i in range(len(table)):
        shape, table.polys[i] = table.polys[i], None
        attributes = {c: v[i] for c, v in table.columns.items()}
        if why := _dropped(rules, attributes):
            dropped[why] = dropped.get(why, 0) + 1
            continue
        if not any(len(p) and len(p[0]) >= 4 for p in shape):
            dropped["no outline"] = dropped.get("no outline", 0) + 1
            continue
        ident = spec["id"].get("prefix", "") + attributes[spec["id"]["column"]]
        n = seen[ident] = seen.get(ident, 0) + 1
        shown = next((r["tag"] for r in lands if rec.matches(r, attributes[r["column"]])), tag)
        units.append(_unit(f"{ident}#{n}" if n > 1 else ident, spec, attributes, clean, rules, shown))
        polys.append(shape)
    del table
    feats = _outlines(spec, units, polys, cache, tolerance_m)
    layer = _open(units, feats, name, spec, cache, tolerance_m)
    index = {u.id: k for k, u in enumerate(units)}
    row_unit = np.array([index[i] for i in layer.column("id")], dtype=np.int64)
    return Level(name, doc["iso3"], _source(doc, spec), units, layer, row_unit, feats, dropped)


def _source(doc, spec):
    return spec.get("source", doc["source"])["id"]


def _belongs(column, level, doc):
    """Whether a column a rule reads is one of this level's own file (admN_ columns are only in the
    files of level N and finer, and a rule about them is only for those)."""
    if column.startswith("adm") and column[3:4].isdigit():
        return int(column[3]) <= int(level[-1])
    return level == doc["town"]


def _dropped(rules, attributes):
    for r in rules.get("drop", ()):
        if r["column"] in attributes and rec.matches(r, attributes[r["column"]]):
            return r["why"]
    return None


def _unit(ident, spec, attributes, clean, rules, tag):
    names, published = {}, []
    lead = tag if any(n["tag"] == tag for n in spec["names"]) else spec["names"][0]["tag"]
    for n in spec["names"]:
        raw = attributes[n["column"]]
        if "matches" in n:  # two names in one column: "Merano/Meran"
            found = re.search(n["matches"], raw)
            raw = found[1].strip() if found else ""
        if n["tag"] == lead and not raw:
            raw = clean.names.get(ident, "")  # a name the reader takes for none: Italy's comune None
        if not raw or raw in (attributes[c] for c in n.get("unless", ())):
            continue
        shown = clean(raw)
        if n["tag"] == lead and ident in clean.names:
            shown = raw = clean.names[ident]  # the source has another unit's name: no alias either
        names.setdefault(n["tag"], shown)
        if raw != shown:
            published.append(raw)
    local = names.get(tag, "")
    plain = tuple(t for t, name in names.items() if t != tag and bare(name, local))
    published += [names.pop(t) for t in plain]
    out = [r for r in rules.get("not_municipal", ()) if r["column"] in attributes]
    kind = spec.get("type", {})
    unit = Unit(
        ident,
        names.get(tag) or next(iter(names.values()), ""),
        names,
        tuple(dict.fromkeys(published)),
        attributes,
        kind.get("value") or attributes.get(kind.get("column"), ""),
        municipal=bool(names) and not any(rec.matches(r, attributes[r["column"]]) for r in out),
    )
    unit.bare = plain
    unit.keys = frozenset(k for t in (*names.values(), *published) if (k := key(t)))
    return unit


def _outlines(spec, units, polys, cache, tolerance_m):
    ids = hashlib.sha256("\0".join(u.id for u in units).encode()).hexdigest()[:12]
    path = Path(cache) / "outlines" / f"{spec['sha256'][:16]}-{ids}-{tolerance_m:g}-{CODE_VERSION}.pkl"
    if path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    shapes = [(p, u.id) for p, u in zip(polys, units, strict=True)]
    polys.clear()
    feats = geometry.features(shapes, tolerance_m)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{id(feats)}.part")
    with open(tmp, "wb") as f:
        pickle.dump(feats, f, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(path)
    return feats


def _open(units, feats, name, spec, cache, tolerance_m):
    """The units as an open polygon layer, from a one-layer pack in the cache."""
    from placewise.packs import open_pack
    from placewise.packs.writer import write_pack

    body = json.dumps([spec["sha256"], [u.id for u in units], tolerance_m, CODE_VERSION])
    stem = "check-" + hashlib.sha256(body.encode()).hexdigest()[:16]
    path = Path(cache) / "checks" / f"{stem}-2026.12"
    if not (path / "pack.json").exists():
        columns = {"id": [u.id for u in units], "name": [u.name for u in units]}
        layer = LayerData(name, "polygon", columns, ("trial",), features=feats)
        path = write_pack(path.parent, stem, "2026.12", [layer], created="2026-12-01T00:00:00Z")
    return open_pack(path)[name]


def _from_pack(doc, name, packs):
    """A Level over the rows a published pack already has."""
    spec = doc["layers"][name]
    layer, rows = files.pack_rows(spec, name, packs, doc["iso3"])
    tags = [f for f in layer.fields if f.startswith("name_")]
    columns = {f: layer.column(f) for f in ("id", "name", "type", *tags)}
    rules, clean, units = doc.get("filter", {}), Cleaner(doc.get("clean", {})), []
    tag = doc.get("clean", {}).get("show_tag", "en")
    if rules.get("drop"):
        raise rec.RecordError(f"{doc['iso3']}: a published pack's units can't be dropped: use not_municipal")
    names = [{"column": f, "tag": f[5:].replace("_", "-")} for f in tags]
    # `name` repeats one of the tagged names; alone, its language is not known
    fake = {"names": names or [{"column": "name", "tag": "und"}], "type": {"column": "type"}}
    for r in rows.tolist():
        attributes = {f: str(c[r]) for f, c in columns.items()}
        units.append(_unit(attributes["id"], fake, attributes, clean, rules, tag))
    row_unit = np.full(layer.count, -1, dtype=np.int64)
    row_unit[rows] = np.arange(len(rows))
    return Level(name, doc["iso3"], _source(doc, spec), units, layer, row_unit)


def engine_values(unit):
    """What the engine reads of a unit, by column (ENGINE_KEYS)."""
    return {
        "municipal": "1" if unit.municipal else "",
        "geonames": unit.geonames,
        "city_geonames": unit.city_geonames,
        "city_unit": unit.city_unit,
        "town_names": "1" if unit.town_names else "",
    }


def layer_data(level):
    """The Level as a pack layer, rows by id (packbuild/docs/municipal.md, "Columns")."""
    order = sorted(range(len(level.units)), key=lambda k: level.units[k].id)
    units = [level.units[k] for k in order]
    columns = {
        "id": [u.id for u in units],
        "name": [u.name for u in units],
        "country": [BY_ALPHA3[level.iso3].alpha2] * len(units),
        "type": [u.type for u in units],
        **{key: [engine_values(u)[key] for u in units] for key in ENGINE_KEYS},
        "aliases": ["|".join(t.replace("|", "/") for t in u.published) for u in units],
        "source": [level.source] * len(units),
    }
    for tag in sorted({t for u in units for t in u.names}):
        columns[tag_field(tag)] = [u.names.get(tag, "") for u in units]
    feats = [dataclasses.replace(level.feats[k]) for k in order]
    sources = (level.source, "geonames")  # each row's own is its `source`; the ids are GeoNames'
    return LayerData(level.name, "polygon", columns, sources, features=feats)
