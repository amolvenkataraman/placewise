"""Area lookup (docs/area-lookup.md): the areas `Geocoder.lookup_area_many` takes
(read by the compiled core, placewise._core.Area) and the engine's answers as AreaResults."""

import numpy as np

from placewise import _core
from placewise.model import AreaResult

from . import _ondemand
from ._results.build import build as build_results


def lookup_area_many(geo, areas, worldview, near, languages):
    areas = [_core.Area(a) for a in areas]
    prefs = geo.names.prefs(languages)
    order, locked = geo._order(worldview)
    if not areas:
        return []
    # placewise.overrides' engine applies its rules over the area itself, below
    rules = geo.overrides if hasattr(geo.overrides, "apply_area") else None
    effects = [] if rules is not None else _hook_effects(geo.overrides)
    # auto mode: the packs the areas' corners and centres need
    lats, lons = zip(*(p for a in areas for p in a.around()), strict=True)
    _ondemand.before_lookup(geo, lats, lons, worldview, languages)
    found, straddles, distances, at, _why = geo._engine.results_area(
        areas, list(order), bool(near), True, geo._lookup_settings, prefs, effects,
    )  # fmt: skip
    lat = np.array([points[0][0] for points in at], dtype=np.float64)
    lon = np.array([points[0][1] for points in at], dtype=np.float64)
    results = build_results(geo, lat, lon, found, locked, prefs)
    out = []
    for r, s, d, area in zip(results, straddles, distances, areas, strict=True):
        s, d = tuple(s), {k: tuple(v) for k, v in d.items()}
        if rules is not None:
            relabel = geo._relabel if geo._overrides_relabel else None
            r, s, d = rules.apply_area(r, area, s, d, relabel=relabel)
            d = {k: tuple(v) for k, v in d.items()}
        out.append(AreaResult(r, s, d))
    return out


def _hook_effects(overrides):
    """What a plain `apply(result, lat, lon)` hook may change, as [(field names, _core.Area)], None
    for every field or anywhere: its `area_effects`, or everything when it declares none
    (docs/area-lookup.md, "Override hooks"). Those fields straddle where the extent meets an area."""
    if overrides is None:
        return []
    return [
        (None if fields is None else list(fields), None if extent is None else _core.Area(extent))
        for fields, extent in getattr(overrides, "area_effects", ((None, None),))
    ]
