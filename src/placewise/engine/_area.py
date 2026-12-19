"""Area lookup (docs/area-lookup.md): the areas `Geocoder.lookup_area_many` takes
(read by the compiled core, placewise._core.Area) and the engine's answers as AreaResults."""

import numpy as np

from placewise import _core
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
    areas = [_core.Area(a) for a in areas]
    prefs = geo.names.prefs(languages)
    order, locked = geo._order(worldview)
    if not areas:
        return []
    # auto mode: the packs the areas' corners and centres need
    lats, lons = zip(*(p for a in areas for p in a.around()), strict=True)
    _ondemand.before_lookup(geo, lats, lons, worldview)
    found, straddles, distances, at, _why = geo._engine.results_area(
        areas, list(order), bool(near), True, geo._lookup_settings, prefs, _opaque_overrides(geo.overrides),
    )  # fmt: skip
    lat = np.array([points[0][0] for points in at], dtype=np.float64)
    lon = np.array([points[0][1] for points in at], dtype=np.float64)
    results = build_results(geo, lat, lon, found, locked, prefs)
    out = []
    for r, s, d, area in zip(results, straddles, distances, areas, strict=True):
        s, d = tuple(s), {k: tuple(v) for k, v in d.items()}
        if geo.overrides is not None and not _opaque_overrides(geo.overrides):
            relabel = geo._relabel if geo._overrides_relabel else None
            r, s, d = geo.overrides.apply_area(r, area, s, d, relabel=relabel)
            d = {k: tuple(v) for k, v in d.items()}
        out.append(AreaResult(r, s, d))
    return out


def _opaque_overrides(overrides):
    """Whether overrides could change answers in ways an area can't be tested against: a plain
    `apply(result, lat, lon)` hook (every field then straddles). placewise.overrides' engine
    applies its rules over the area itself (`apply_area`)."""
    return overrides is not None and not hasattr(overrides, "apply_area")
