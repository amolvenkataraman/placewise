"""Mark the rows of a published pack whose layer already is the municipality (packbuild.coverage.grade
MUNICIPAL, and what a record finds): the pack again under a new version, with the columns `municipal`,
`geonames` and `city_geonames` added to that layer, the names its record cleans, and the names
table of its units. Outlines, ids, row
order and the name index are the published ones, so no border ships twice and no id changes.

This serves trials, whose input is the published pack. A release rebuilds the pack from its raw
source with the same columns (packbuild/docs/municipal.md, "Into a release").
"""

import json
from pathlib import Path

import numpy as np

from .read.units import ENGINE_KEYS, engine_values


def write(source, target, version, marked, languages):
    """Write `target` from the .pw `source` with the [(record, Level)] of `marked`; `languages`: the
    language policy for the units' names."""
    from placewise import _core

    from . import tables
    from .build import about

    pack = _core.Pack(str(source))
    manifest = _manifest(pack)
    sections = {}  # name -> [name, dtype code, shape, bytes]
    for name, code, _, shape, *_ in pack.sections():
        if _copied(name):
            sections[name] = [name, code, list(shape), bytes(pack.section(name))]
    for layer in sorted({level.name for _, level in marked}):
        _mark(manifest, sections, layer, [level for _, level in marked if level.name == layer])
    ids = {level.name: level.layer.column("id") for _, level in marked}
    countries = [str(level.layer.column("country")[_first(level)]) for _, level in marked]
    found = tables.names([(c, level) for c, (_, level) in zip(countries, marked, strict=True)])
    tables.add(manifest, sections, ids, found, languages)
    manifest["version"] = version
    manifest["sources"] = list(dict.fromkeys([*manifest["sources"], "geonames"]))
    manifest["marked_from"] = pack_label(manifest, source)
    for code, (doc, level) in zip(countries, marked, strict=True):
        manifest.setdefault("municipal", {})[code] = about(doc, level)
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    Path(target).unlink(missing_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
    _core.write_pw(text, [tuple(s) for s in sections.values()], str(target), level=19, threads=2)
    return target


def _first(level):
    return np.flatnonzero(level.row_unit >= 0)[0]


def pack_label(manifest, source):
    return Path(source).stem if manifest.get("name") else ""


def _manifest(pack):
    doc = pack.manifest
    return json.loads(doc) if isinstance(doc, str | bytes) else json.loads(json.dumps(doc))


def _mark(manifest, sections, layer, levels):
    fields = manifest["layers"][layer]["fields"]
    strings = bytearray(sections[f"{layer}/strings"][3])
    offsets = {"": 0}

    def offset(text):
        if text not in offsets:
            offsets[text] = len(strings)
            strings.extend(text.encode("utf-8") + b"\0")
        return offsets[text]

    if strings[:1] != b"\0":
        raise ValueError(f"{layer}: the strings don't start with the empty one")
    count = manifest["layers"][layer]["count"]
    columns = {k: _column(sections, f"{layer}/col/{k}", count) for k in ENGINE_KEYS}
    shown = {}
    for level in levels:
        for row, k in enumerate(level.row_unit.tolist()):
            if k < 0:
                continue
            unit = level.units[k]
            for key, value in engine_values(unit).items():
                columns[key][row] = offset(value)
            for field, new in _renamed(level, unit, row).items():
                shown.setdefault(field, []).append((row, offset(new)))
    if "source" not in fields:  # GeoNames joins the layer's one source: say which row is whose
        (only,) = manifest["layers"][layer]["sources"]
        columns["source"] = np.full(count, offset(only), dtype="<u4")
    sources = manifest["layers"][layer]["sources"]
    manifest["layers"][layer]["sources"] = list(dict.fromkeys([*sources, "geonames"]))
    for key, values in columns.items():
        fields[key] = {"type": "str"}
        sections[f"{layer}/col/{key}"] = [f"{layer}/col/{key}", 4, [count], values.astype("<u4").tobytes()]
    for field, changes in shown.items():
        values = _column(sections, f"{layer}/col/{field}", count)
        for row, at in changes:
            values[row] = at
        sections[f"{layer}/col/{field}"][3] = values.tobytes()
    sections[f"{layer}/strings"][2:] = [[len(strings)], bytes(strings)]


def _column(sections, name, count):
    if name in sections:
        return np.frombuffer(sections[name][3], dtype="<u4").copy()
    return np.zeros(count, dtype="<u4")


def _renamed(level, unit, row):
    """{column: name} of the names the record's clean-up changes; the published ones stay in the
    name index, so a search still finds them."""
    out = {}
    for tag, name in [*unit.names.items(), *((t, "") for t in unit.bare if t not in unit.names)]:
        field = "name" if tag == "und" else "name_" + tag.replace("-", "_")
        if field in level.layer.fields and str(level.layer.column(field)[row]) != name:
            out[field] = name
    if unit.name and str(level.layer.column("name")[row]) != unit.name:
        out["name"] = unit.name
    return out


def _copied(name):
    """Whether a section is handed on: the writer makes the border trees and the dictionaries of common
    values (southern-europe has them) again, and refuses them under their names."""
    return name != "manifest" and "/edges/" not in name and not name.startswith("dict/")
