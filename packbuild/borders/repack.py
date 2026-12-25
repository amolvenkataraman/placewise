"""A published world pack with its land borders corrected: every other section keeps its bytes.

For a trial where the raw sources are not at hand. A release builds its world pack from them
(packbuild.world --border-packs), so names tables, search and worldviews see the corrected layers too;
here they are the published pack's, which refer to rows and ids alone, and those don't change."""

import json
from pathlib import Path

import numpy as np
import shapely

from placewise.packs import open_pack
from placewise.packs._arrays import polygon_geometry
from placewise.packs._geometry import grid_index, planar

from ..pack3.convert import section_list
from .lines import caveats
from .outlines import move, sources
from .shapes import from_layer, to_feature

LAYERS = ("countries", "admin1")


class _Blank:
    """What to_feature reads of a Feature."""

    properties, id = {}, None


def repack(world, out, official, version=None, level=19):
    """Write `out` from the world pack file `world`; returns the outlines.Report."""
    from placewise import _core

    pack, core = open_pack(Path(world)), _core.Pack(str(world))
    manifest = core.manifest
    manifest = json.loads(manifest) if isinstance(manifest, str) else dict(manifest)
    layers = {n: (_columns(pack[n]), from_layer(pack[n])) for n in LAYERS}
    cities = pack["cities"]
    towns = (shapely.points(np.asarray(cities.lon), np.asarray(cities.lat)),
             list(cities.column("country")), list(cities.column("name")))  # fmt: skip
    new, units, report = move(*layers.values(), from_layer(pack["worldviews"]), towns, official)
    used, replaced = sources(report, official), {}
    for name, changed in zip(LAYERS, (new, units), strict=True):
        geoms = [changed.get(i, g) for i, g in enumerate(layers[name][1])]
        meta = manifest["layers"][name]
        priority = np.asarray(pack[name]._array("priority"), np.int64) if meta["priority"] else None
        replaced.update(_sections(name, geoms, meta, priority))
        meta["sources"] = list(dict.fromkeys((*meta["sources"], *used)))
    manifest["sources"] = list(dict.fromkeys((*manifest["sources"], *used)))
    if found := caveats(used):
        manifest["caveats"] = {**manifest.get("caveats", {}), **found}
    manifest["version"] = version or manifest["version"]
    write(core, manifest, replaced, out, level)
    return report


def write(core, manifest, replaced, out, level=19):
    """Write `out`: the opened pack `core` with `manifest`, and the `replaced` sections."""
    from placewise import _core

    out = Path(out)
    first = out.with_name(out.name + ".noindex")
    fresh = {n: (n, code, shape, data) for n, code, shape, data in section_list(replaced)}
    rows = []
    for name, code, _, shape, *_ in core.sections():
        if name == "manifest" or name.startswith("dict/") or "/edges/" in name or "/tree" in name:
            continue  # the writer's own, and add_prebuilt's
        rows.append(fresh.pop(name, None) or (name, code, list(shape), bytes(core.section(name))))
    try:
        text = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
        _core.write_pw(text, [*rows, *fresh.values()], str(first), level=level, threads=1, compress=False,
                       dictionaries=True)  # fmt: skip
        _core.add_prebuilt(str(first), str(out), level=level, threads=1, compress=True, dictionaries=True,
                           per_feature=False)  # fmt: skip
    finally:
        first.unlink(missing_ok=True)


def _columns(layer):
    return {k: list(layer.column(k)) for k in ("id", "iso2", "adm0_a3") if k in layer.fields}


def _sections(name, geoms, meta, priority):
    """A polygon layer's geometry and grid sections, and its extent in `meta`, as pack3.convert makes
    them: the grid lists a cell's candidates by the row they had before the Hilbert order."""
    n = len(geoms)
    old = np.arange(n) if priority is None else priority  # row -> its place in priority order
    order = np.argsort(old, kind="stable")
    features = [to_feature(g, _Blank) for g in geoms]
    ranked = polygon_geometry(name, _Layer([features[i] for i in order]), n)
    cell_deg = meta["grid"]["cell_deg"]
    rows, cols = planar.grid_shape(cell_deg)
    cell, items, inside, extent = grid_index.crop(*grid_index.build(ranked, cell_deg), rows, cols)
    meta["grid"] = {"cell_deg": cell_deg, **extent}
    geom = polygon_geometry(name, _Layer(features), n)
    out = {f"{name}/geom/{k.removesuffix('.npy')}": v for k, v in geom.items()}
    out[f"{name}/grid/cell"] = cell.astype("<i8")
    out[f"{name}/grid/items"] = order[items].astype("<i4")
    out[f"{name}/grid/inside"] = np.where(inside >= 0, order[np.maximum(inside, 0)], -1).astype("<i4")
    return out


class _Layer:
    def __init__(self, features):
        self.features = features
