"""Area lookup (docs/area-lookup.md): the areas `Geocoder.lookup_area_many` takes, read into what
the engine takes, and its answers into AreaResults."""

import numpy as np

from placewise.model import AreaResult

from . import _ondemand
from ._results.build import build as build_results


def one(south, west, north, east, polygon):
    """The area of `Geocoder.lookup_area`'s arguments: a box, or a polygon (not both)."""
    if polygon is not None:
        if (south, west, north, east) != (None, None, None, None):
            raise ValueError("give a box or a polygon, not both")
        return polygon
    if None in (south, west, north, east):
        raise ValueError("a box needs south, west, north and east")
    return (south, west, north, east)


def lookup_area_many(geo, areas, worldview, near, languages):
    specs = [_area_spec(a) for a in areas]
    prefs = geo.names.prefs(languages)
    order, locked = geo._order(worldview)
    if not specs:
        return []
    boxes = [b for kind, value in specs for b in _area_boxes(kind, value)]
    if boxes:  # auto mode: the packs the areas' corners and centres need
        lats, lons = [], []
        for s, w, n, e in boxes:
            middle = (w + e) / 2 if w <= e else ((w + e + 360) / 2 + 180) % 360 - 180
            lats += [s, s, n, n, (s + n) / 2]
            lons += [w, e, w, e, middle]
        _ondemand.before_lookup(geo, lats, lons, worldview)
    parks = geo.parks is not None
    found, straddles, distances, at, _why = geo._engine.results_area(
        specs, list(order), bool(near), parks, geo._lookup_settings,
        geo.parks.names if parks else None, prefs, _opaque_overrides(geo.overrides),
    )  # fmt: skip
    geo._registered()
    lat = np.array([points[0][0] for points in at], dtype=np.float64)
    lon = np.array([points[0][1] for points in at], dtype=np.float64)
    results = build_results(geo, lat, lon, found, locked, prefs)
    out = []
    for r, s, d, spec in zip(results, straddles, distances, specs, strict=True):
        s, d = tuple(s), {k: tuple(v) for k, v in d.items()}
        if geo.overrides is not None and not _opaque_overrides(geo.overrides):
            relabel = geo._relabel if geo._overrides_relabel else None
            r, s, d = geo.overrides.apply_area(r, spec, s, d, relabel=relabel)
            d = {k: tuple(v) for k, v in d.items()}
        out.append(AreaResult(r, s, d))
    return out


def _opaque_overrides(overrides):
    """Whether overrides could change answers in ways an area can't be tested against: a plain
    `apply(result, lat, lon)` hook (every field then straddles). placewise.overrides' engine
    applies its rules over the area itself (`apply_area`)."""
    return overrides is not None and not hasattr(overrides, "apply_area")


def _area_spec(area):
    """("box", (south, west, north, east)) or ("polygons", [[ring, hole, ...], ...]) for an area
    as lookup_area_many takes it (a ValueError for anything else)."""
    if isinstance(area, dict):
        geometry = area.get("geometry", area) if area.get("type") == "Feature" else area
        kind, coords = geometry.get("type"), geometry.get("coordinates")
        if kind == "Polygon":
            return "polygons", [_rings(coords)]
        if kind == "MultiPolygon":
            return "polygons", [_rings(p) for p in coords]
        raise ValueError(f"an area's geometry must be a Polygon or a MultiPolygon, not {kind!r}")
    if not isinstance(area, list | tuple) or not area:
        raise ValueError(f"an area is a (south, west, north, east) box or a polygon, not {area!r}")
    if len(area) == 4 and all(isinstance(v, int | float) and not isinstance(v, bool) for v in area):
        return "box", tuple(float(v) for v in area)
    depth, x = 0, area
    while isinstance(x, list | tuple) and x:
        depth, x = depth + 1, x[0]
    if depth == 2:
        return "polygons", [_rings([area])]
    if depth == 3:
        return "polygons", [_rings(area)]
    if depth == 4:
        return "polygons", [_rings(p) for p in area]
    raise ValueError("a polygon is a ring of [lon, lat] vertices, a list of rings, or a list of polygons")


def _rings(rings):
    return [[(float(v[0]), float(v[1])) for v in ring] for ring in rings]


def _area_boxes(kind, value):
    """The (south, west, north, east) boxes around an area, for the packs auto mode fetches."""
    if kind == "box":
        return [value] if all(np.isfinite(value)) else []
    boxes = []
    for rings in value:
        xs = [x for x, _ in rings[0]] if rings and rings[0] else []
        ys = [y for _, y in rings[0]] if rings and rings[0] else []
        if xs:
            boxes.append((min(ys), min(xs), max(ys), max(xs)))
    return boxes
