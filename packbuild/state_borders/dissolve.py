"""The states of a record: its units' outlines joined, so that a point is in the state its town is in.

The units come as packbuild.municipal_borders reads them (simplified together, or a published
pack's rows), and the joined outline keeps their vertices: nothing is simplified again. What is left
between two units of one state is no lake but a seam: a hole narrower than THIN_M on average is
filled."""

import math
import re

import numpy as np

from placewise.model import Feature, Outline

from ..municipal_borders.read import units as reader
from ..municipal_borders.read.geometry import THIN_M
from . import record as rec

E7 = 1e7
LOST = 0.005  # the share of its units' ground a state may differ by, for overlaps and seams
_M_PER_E7 = 6_371_008.8 * math.pi / 180 / E7


def units(doc, cache, packs, spec=None):
    """(the units, their placewise Features) of a record's unit layer."""
    given = rec.as_municipal(doc, spec)
    level = reader.load(_with_state(given, doc if spec is None else {}), given["town"], cache, packs)
    feats = level.feats
    if feats is None:  # a published pack's rows
        row = {int(u): r for r, u in enumerate(level.row_unit) if u >= 0}
        feats = [level.layer.feature(row[k]) for k in range(len(level.units))]
    return level.units, feats


def _with_state(given, doc):
    """The units' reader keeps the columns a roll-up reads: the state's code is one."""
    column = doc.get("state", {}).get("column")
    if not column or given["layers"][given["town"]]["format"] == "pack":
        return given
    name = re.sub(r"_pcode$", "_name", column)
    return given | {"rollups": [{"by": column, "name": name}]}


def state_of(doc, found, shapes, cache, packs):
    """Per unit, the key of its state as the record's rule and moves say, or None: in no state, or
    in one the record leaves out."""
    rule = doc["state"]
    if "within" in rule:
        parents, feats = units(doc, cache, packs, rule["within"])
        own = rule.get("column")  # else the id: a file may have no code but the state's name
        code = [_code(rule, p.attributes[own] if own else p.attributes.get("id") or p.id) for p in parents]
        keys = [None if k is None else code[k] for k in _within(shapes, [polygon(f) for f in feats])]
    else:
        keys = [_code(rule, u.attributes[rule["column"]]) for u in found]
    moved = {}
    for move in doc.get("moves", ()):
        moved |= dict.fromkeys(move["units"], move["to"])
    prefix = sorted(moved, key=len, reverse=True)
    for k, u in enumerate(found):
        if hit := next((p for p in prefix if u.id.startswith(p)), None):
            keys[k] = moved[hit]
    return [None if not k or k in doc.get("left_out", {}) else k for k in keys]


def _code(rule, value):
    if "matches" not in rule:
        return value
    hit = re.search(rule["matches"], value)
    return hit.group(1) if hit else None


def _within(shapes, parents):
    """Per shape, the parent holding most of its area, or None for one touching none."""
    import shapely

    tree, out = shapely.STRtree(parents), []
    for s in shapes:
        near = np.sort(tree.query(s, predicate="intersects"))
        if len(near) > 1:
            share = shapely.area(shapely.intersection(np.array(parents, dtype=object)[near], s))
            near = near[[int(np.argmax(share))]]
        out.append(int(near[0]) if len(near) else None)
    return out


def polygon(feature):
    """A placewise Feature as a valid shapely shape in 1e-7 degrees (whole numbers: shared
    vertices stay shared). Its outlines are joined one by one: a city given as its wards has outlines
    side by side, and mending them as one shape would cut out whatever two of them share."""
    import shapely

    polys, drawn = [], 0.0
    for o in feature.outlines:
        rings = [np.round(np.array(r, dtype=np.float64)[:, ::-1] * E7) for r in o.rings if len(r) >= 3]
        if rings:
            polys.append(shapely.make_valid(shapely.Polygon(rings[0], rings[1:])))
            areas = [shapely.Polygon(r).area for r in rings]
            drawn += areas[0] - sum(areas[1:])
    shape = shapely.union_all(polys)
    if shape.area < (1 - LOST) * drawn:
        raise rec.RecordError(f"{feature.id}: {shape.area / drawn:.1%} of its outlines' ground")
    return shape


def dissolve(shapes, keys):
    """{state: its placewise outlines} of the units' shapes."""
    import shapely

    by_state = {}
    for shape, key in zip(shapes, keys, strict=True):
        if key is not None:
            by_state.setdefault(key, []).append(shape)
    out = {}
    for key in sorted(by_state):
        whole = shapely.set_precision(shapely.union_all(by_state[key]), 1.0)
        out[key] = tuple(_outline(p) for p in _polygons(whole))
        given, made = sum(s.area for s in by_state[key]), sum(p.area for p in _polygons(whole))
        if not out[key] or abs(made - given) > LOST * given:
            raise rec.RecordError(f"state {key} has {made / given:.1%} of its units' ground")
    return out


def _polygons(shape):
    """The polygons of any shape, at any depth: units that touch in a line leave the line beside them."""
    import shapely

    if shape.geom_type == "Polygon":
        return [shape] if shape.area else []
    return [p for part in getattr(shape, "geoms", ()) for p in _polygons(shapely.make_valid(part))]


def _outline(poly):
    rings = [poly.exterior, *(r for r in poly.interiors if not _seam(r))]
    return Outline(tuple(_latlon(np.asarray(r.coords)[:-1]) for r in rings))


def _seam(ring):
    """Whether a hole is only the seam between two units drawn apart."""
    xy = np.asarray(ring.coords)
    squeeze = math.cos(math.radians(float(xy[:, 1].mean()) / E7))
    x, y = xy[:, 0] * squeeze * _M_PER_E7, xy[:, 1] * _M_PER_E7
    x, y = x - x[0], y - y[0]
    area = abs(float((x[:-1] * y[1:] - x[1:] * y[:-1]).sum())) / 2
    length = float(np.hypot(np.diff(x), np.diff(y)).sum())
    return 2 * area < THIN_M * length


def _latlon(xy):
    return tuple(zip((xy[:, 1] / E7).tolist(), (xy[:, 0] / E7).tolist(), strict=True))


def features(outlines, ids):
    """placewise Features of `dissolve`'s states, in the order of `ids` {key: id}."""
    return [Feature(outlines[key], {}, ident) for key, ident in ids.items()]
