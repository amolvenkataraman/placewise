"""The world-regions pack: the curated regions of countries without a pack that draws its own (usa,
can and ind do), one polygon layer `regions` (packbuild.regions_layer).

Each file of datasets/regions names the layers its members are rows of: `"units":
["jpn-states/states", "world/admin1"]`, best first; a member comes from the first that has it. The
units are those of finished packs, whose borders are simplified one by one, so the slivers that leaves
are filled as in `official`."""

import json
import logging
import shutil
from pathlib import Path

from .. import regions
from ..layer import write_pack
from ..names import for_pack
from ..regions_layer import check_members, feature_rings, region_layer, union
from .official import filled

log = logging.getLogger(__name__)
PACK = "world-regions"


def load(folder, drafts=False):
    """[(units, regions)] of the files that name `units`, checked with every other file of the folder."""
    found = {r["id"]: r for r in regions.load(Path(folder), drafts=drafts)}
    out = []
    for path in sorted(Path(folder).glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        kept = [found[r["id"]] for r in doc["regions"] if r["id"] in found]
        if doc.get("units") and kept:
            out.append((doc["units"], kept))
    return out


def layer(files, open_layer):
    """The `regions` LayerData; `open_layer("jpn-states/states")` gives an open polygon layer."""
    entries, shapes, sources = [], {}, []
    for units, kept in files:
        members = {}
        for name in units:
            opened = open_layer(name)
            wanted = {m for r in kept for m in r["members"]} - set(members)
            rows = [(i, u) for i, u in enumerate(opened.column("id")) if u in wanted]
            members |= {u: opened.feature(i) for i, u in rows}
            sources += _sources(opened, [i for i, _ in rows])
        check_members(kept, members)
        for r in kept:
            shapes[r["id"]] = filled(union(r["id"], feature_rings(members[m] for m in r["members"])))
        entries += kept
    return region_layer(entries, shapes, sources)


def _sources(opened, rows):
    """The registry ids of the rows' outlines: each row's own where the layer says, else the layer's."""
    if "source" not in opened.fields:
        return opened.sources if rows else ()
    column = opened.column("source")
    return sorted({column[i] for i in rows})


def write(out, version, files, open_layer):
    """`<out>/world-regions-<version>.pw`."""
    from ..pack3.convert import convert

    data = layer(files, open_layer)
    about = {"kind": "regions", "covers": sorted(set(data.columns["country"])), "requires": ["world"]}
    folder = Path(out) / "schema2"
    shutil.rmtree(folder / f"{PACK}-{version}", ignore_errors=True)
    path = write_pack(folder, PACK, version, [data], names=for_pack(PACK, [data]), about=about)
    target = Path(out) / f"{PACK}-{version}.pw"
    target.unlink(missing_ok=True)
    convert(path, target, level=19, threads=2)
    log.info("%s: %d regions", target.name, len(data.columns["id"]))
    return target
