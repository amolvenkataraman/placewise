"""Write a country's official states: the pack `<iso3>-states` with one layer, `states`
(docs/pack-format.md, "Official states")."""

import json
import logging
import shutil
from pathlib import Path

from placewise.constants.countries.countries import BY_ALPHA3
from placewise.constants.naming import STATES_LAYER
from placewise.model import Feature

from .. import archive, lockfile
from ..layer import LayerData, write_pack
from ..municipal_borders.read import files
from ..municipal_borders.record import BUILDABLE
from ..names import LayerNames, Rank
from ..names import build as build_names
from . import dissolve
from . import record as rec

log = logging.getLogger(__name__)
VERSION = "2026.12.2"
CREATED = "2026-12-25T00:00:00Z"
SHARED = 0.05  # of the ground of either, for a state to have replaced an old admin1
RANK = Rank(base=0.7)  # as a small admin1's of the world pack


def states(doc, cache, packs):
    """(the record's states {key: outlines}, how many units each is made of)."""
    found, feats = dissolve.units(doc, cache, packs)
    shapes = [dissolve.polygon(f) for f in feats]
    keys = dissolve.state_of(doc, found, shapes, cache, packs)
    if unknown := sorted({k for k in keys if k} - set(doc["states"])):
        raise rec.RecordError(f"{doc['iso3']}: states {unknown} are not in the record")
    counts = {}
    for k in keys:
        counts[k] = counts.get(k, 0) + 1
    outlines = dissolve.dissolve(shapes, keys)
    if missing := sorted(set(doc["states"]) - set(outlines)):
        raise rec.RecordError(f"{doc['iso3']}: no unit is in the states {missing}")
    return outlines, counts


def layer(doc, outlines, world):
    """The `states` LayerData: a state the world pack has carries its id, and its name where the
    record gives none."""
    admin1 = world["admin1"]
    known = {str(i): r for r, i in enumerate(admin1.column("id"))}
    names, codes = admin1.column("name"), admin1.column("code")
    ids = {k: doc["states"][k]["id"] for k in sorted(outlines, key=lambda k: doc["states"][k]["id"])}
    entries = [doc["states"][k] for k in ids]
    rows = [known.get(i, -1) for i in ids.values()]
    for e, r in zip(entries, rows, strict=True):
        if r < 0 and not e.get("name"):
            raise rec.RecordError(f"{doc['iso3']}: {e['id']} is not in the world pack and has no name")
    source = doc["source"]["id"]
    columns = {
        "id": list(ids.values()),
        "name": [e.get("name") or str(names[r]) for e, r in zip(entries, rows, strict=True)],
        "country": [BY_ALPHA3[doc["iso3"]].alpha2] * len(ids),
        "code": [
            e.get("code") or (str(codes[r]) if r >= 0 else _iso(e["id"]))
            for e, r in zip(entries, rows, strict=True)
        ],
        "type": [e.get("type", doc.get("type", "")) for e in entries],
        "source": [source] * len(ids),
        "in_world": ["1" if r >= 0 else "" for r in rows],
    }
    if "replaced" in doc:
        columns["replaces"] = replaces(doc, [outlines[k] for k in ids], admin1, known)
    for tag in sorted({t for e in entries for t in e.get("names", {})}):
        columns[f"name_{tag.replace('-', '_')}"] = [e.get("names", {}).get(tag, "") for e in entries]
    feats = dissolve.features(outlines, ids)
    return LayerData(STATES_LAYER, "polygon", columns, (source,), features=feats)


def replaces(doc, outlines, admin1, known):
    """Per state, the ids of the record's `replaced` admin1s whose ground it took, "|" between them:
    those it shares SHARED of its own ground with, or of theirs."""
    import shapely

    if missing := [i for i in doc["replaced"]["ids"] if i not in known]:
        raise rec.RecordError(f"{doc['iso3']}: replaced {missing} are not in the world pack")
    shapes = [dissolve.polygon(Feature(o, {}, "")) for o in outlines]
    out = [[] for _ in shapes]
    for ident in sorted(doc["replaced"]["ids"]):
        old = dissolve.polygon(admin1.feature(known[ident]))
        shared = [shapely.intersection(old, s).area for s in shapes]
        took = [k for k, a in enumerate(shared) if a > SHARED * min(old.area, shapes[k].area)]
        if not took:
            raise rec.RecordError(f"{doc['iso3']}: no state took the ground of {ident}")
        for k in took:
            out[k].append(ident)
    return ["|".join(ids) for ids in out]


def _iso(ident):
    """The part of an ISO 3166-2 id after the country: "PS" of iso:ID-PS; empty for another id."""
    return ident.partition("-")[2] if ident.startswith("iso:") else ""


def name_spec(data):
    """The index of a `states` layer: only the states the world pack doesn't have, which it can't
    find itself."""
    others = tuple(c for c in data.columns if c.startswith("name_"))
    return LayerNames(STATES_LAYER, "admin1", aliases=others, rank=RANK, id_codes=("iso:",), skip="in_world")


def run(docs, out, cache, packs, version=VERSION):
    """Build every record of `docs`; returns the .pw paths."""
    from placewise.packs import open_pack

    for doc in docs:
        if doc["status"] not in BUILDABLE:
            raise rec.RecordError(f"{doc['iso3']} is {doc['status']}: {'; '.join(doc['reasons'])}")
    world = open_pack(files.pack_path(packs, "world"))
    paths = []
    for doc in docs:
        outlines, counts = states(doc, cache, packs)
        paths.append(write(doc, layer(doc, outlines, world), counts, Path(out), packs, version))
    return paths


def write(doc, data, counts, out, packs, version=VERSION):
    from ..pack3.convert import convert

    code = BY_ALPHA3[doc["iso3"]].alpha2
    name = f"{doc['iso3'].lower()}-states"
    about = {
        "kind": "country",
        "covers": [code],
        "fallback": ["world"],
        "states": {
            code: {
                "states": len(data.columns["id"]),
                "units": sum(n for k, n in counts.items() if k is not None),
                "source": doc["source"]["id"],
                "date": doc["source"]["date"],
                "known_limits": doc["known_limits"],
            }
        },
    }
    folder = out / "schema2"
    shutil.rmtree(folder / f"{name}-{version}", ignore_errors=True)
    index = build_names([data], [name_spec(data)])
    path = write_pack(folder, name, version, [data], created=CREATED, names=index, about=about)
    lockfile.write_inputs(path, _inputs(doc, packs))
    target = out / f"{name}-{version}.pw"
    target.unlink(missing_ok=True)
    report = convert(path, target, level=19, threads=1)
    target.with_suffix(".report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    log.info("%s: %d states, %.2f MB", target.name, len(data.columns["id"]), target.stat().st_size / 1e6)
    return target


def _inputs(doc, packs):
    """The pack's inputs record (packbuild.lockfile): the units' border file; for units of a pack, that
    pack's own inputs, or the pack itself if it has no record, which a release refuses."""
    spec, source, parts = doc["units"], doc["source"]["id"], [doc["iso3"]]
    folder = doc["iso3"].lower()
    if "url" in spec:
        return [
            lockfile.input_row(source, f"{folder}/{spec['url'].rsplit('/', 1)[1]}", spec["sha256"], parts)
        ]
    path = files.pack_path(packs, spec["pack"])
    if (known := lockfile.recorded(path)) is not None:
        return [{**row, "parts": parts} for row in known if row["source"] == source]
    return [lockfile.input_row(source, f"{folder}/{path.name}", archive.digest(path)[0], parts)]
