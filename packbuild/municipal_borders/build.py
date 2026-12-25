"""Write a country's municipal borders: a pack of their own (`<iso3>-municipal`), or, where a
published pack's layer already is the municipality, that pack again with its rows marked (`flag`)."""

import json
import logging
import shutil
from collections import defaultdict
from pathlib import Path

from placewise.constants.countries.countries import BY_ALPHA3

from .. import lockfile
from ..layer import write_pack
from ..names import LayerNames, Rank
from ..names import build as build_names
from . import flag, tables
from . import record as rec
from .naming import city_units, link, towns
from .read import files, units

log = logging.getLogger(__name__)
VERSION = "2026.12.2"
CREATED = "2026-12-24T00:00:00Z"
RANK = Rank(base=0.45)  # as an admin 2 unit's (packbuild.admin2.packs)
KINDS = {"admin1": "admin1", "admin2": "admin2", "admin3": "admin3", "admin4": "admin3"}


def run(docs, out, cache, packs, version=VERSION):
    """Build every record of `docs`; returns the .pw paths. Records whose town is a layer of the
    same published pack are marked in one copy of it."""
    published, paths = defaultdict(list), []
    languages = tables.policy(files.pack_path(packs, "world"))
    for doc in docs:
        if doc["status"] not in rec.BUILDABLE:
            raise rec.RecordError(f"{doc['iso3']} is {doc['status']}: {'; '.join(doc['reasons'])}")
        level, links = linked(doc, cache, packs)
        for problem in links.problems:
            raise rec.RecordError(f"{doc['iso3']}: {problem}")
        spec = doc["layers"][doc["town"]]
        if spec["format"] == rec.PACK:
            published[spec["pack"]].append((doc, level))
        else:
            paths.append(_write(doc, level, Path(out), version, languages))
    for pack, marked in sorted(published.items()):
        target = Path(out) / f"{pack}-{version}.pw"
        flag.write(files.pack_path(packs, pack), target, version, marked, languages)
        paths.append(target)
    return paths


def linked(doc, cache, packs):
    """(the Level of a record's town, its Links)."""
    known = towns.load(files.pack_path(packs, "world"), BY_ALPHA3[doc["iso3"]].alpha2)
    level = units.load(doc, doc["town"], cache, packs)
    links = link.link(level, known, doc)
    links.problems += city_units.fill(level, doc, packs)
    return level, links


def about(doc, level):
    """What the manifest says of a country's municipal borders."""
    return {
        "layer": level.name,
        "units": sum(u.municipal for u in level.units),
        "source": level.source,
        "date": doc["layers"][level.name].get("source", doc["source"])["date"],
        "known_limits": doc["known_limits"],
    }


def _write(doc, level, out, version, languages):
    from ..pack3.convert import convert

    code = BY_ALPHA3[doc["iso3"]].alpha2
    name = f"{doc['iso3'].lower()}-municipal"
    layer = units.layer_data(level)
    others = ("aliases", *(c for c in layer.columns if c.startswith("name_")))
    index = build_names([layer], [LayerNames(layer.name, KINDS[layer.name], aliases=others, rank=RANK)])
    manifest = {
        "kind": "country",
        "covers": [code],
        "fallback": ["world"],
        "municipal": {code: about(doc, level)},
    }
    folder = out / "schema2"
    shutil.rmtree(folder / f"{name}-{version}", ignore_errors=True)
    path = write_pack(folder, name, version, [layer], created=CREATED, names=index, about=manifest)
    lockfile.write_inputs(path, [_input(doc, level.name)])
    target = out / f"{name}-{version}.pw"
    target.unlink(missing_ok=True)
    named = (tables.names([(code, level)]), languages, {})
    report = convert(path, target, level=19, threads=2, names=named)
    target.with_suffix(".report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    log.info("%s: %d units, %.1f MB", target.name, len(level.units), target.stat().st_size / 1e6)
    return target


def _input(doc, level):
    """The pack's inputs record (packbuild.lockfile): the border file it was built from."""
    spec = doc["layers"][level]
    file = f"{doc['iso3'].lower()}/{spec['url'].rsplit('/', 1)[1]}"
    source = spec.get("source", doc["source"])["id"]
    return {"source": source, "file": file, "sha256": spec["sha256"], "parts": [doc["iso3"]]}
