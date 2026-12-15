"""Distances between points. Pick by need: `equirectangular` for short hops in hot loops,
`haversine` (the default) for labels and thresholds, `geodesic` for reported numbers. The
haversine and the geodesic are computed in Rust (crates/placewise-pack, sphere.rs): the same bits
on every platform."""

import numpy as np

from placewise.constants.earth import MEAN_RADIUS_KM

from ._arrays import as_floats, out, wrap_lon
from .units import convert


def haversine(lat1, lon1, lat2, lon2, radius_km=MEAN_RADIUS_KM):
    """Great-circle distance in km on a sphere. Up to ~0.5 % off the ellipsoid, stable for
    antipodal and coincident points (unlike the spherical law of cosines). Computed in Rust
    (geocoordinates' haversine, libm), so every platform gives the same bits; NaN for a
    non-finite point or a latitude beyond ±90."""
    from placewise import _core

    return _pairwise(_core.haversine, lat1, lon1, lat2, lon2, float(radius_km))


def equirectangular(lat1, lon1, lat2, lon2, radius_km=MEAN_RADIUS_KM):
    """Flat-earth approximation in km: fastest, accurate for short hops (well under 0.1 % below
    ~10 km away from the poles), increasingly wrong over long distances."""
    lat1, lon1, lat2, lon2 = as_floats(lat1, lon1, lat2, lon2)
    x = np.radians(wrap_lon(lon2 - lon1)) * np.cos(np.radians((lat1 + lat2) / 2))
    y = np.radians(lat2 - lat1)
    return out(radius_km * np.hypot(x, y))


def geodesic(lat1, lon1, lat2, lon2):
    """Shortest distance in km on the WGS84 ellipsoid (Karney's algorithm, geocoordinates' port
    in Rust): nanometre-level accuracy, including antipodal points where Vincenty's method fails;
    NaN for a non-finite point or a latitude beyond ±90."""
    from placewise import _core

    return _pairwise(_core.geodesic, lat1, lon1, lat2, lon2)


def _pairwise(fn, *values):
    """fn over broadcast float64 arrays, flattened for the compiled module, in their shape."""
    arrays = np.broadcast_arrays(*as_floats(*values[:4]))
    shape = arrays[0].shape
    flat = [np.ascontiguousarray(a.ravel()) for a in arrays]
    return out(fn(*flat, *values[4:]).reshape(shape))


_METHODS = {"haversine": haversine, "fast": equirectangular, "geodesic": geodesic}


def distance(lat1, lon1, lat2, lon2, method="haversine", units="km"):
    """Distance between points: method "haversine" (default), "fast" (equirectangular) or
    "geodesic" (WGS84); units any length unit `units.convert` knows."""
    try:
        fn = _METHODS[method]
    except KeyError:
        raise ValueError(f"unknown method {method!r}; use one of {', '.join(_METHODS)}") from None
    km = fn(lat1, lon1, lat2, lon2)
    return km if units == "km" else out(convert(km, "km", units))
