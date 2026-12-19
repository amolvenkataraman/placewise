"""Directions and movement on a sphere: bearings, destination points, points along a great circle,
distance from a path, and compass words. Distances in km, angles in degrees. Computed in Rust
(geocoordinates, through crates/placewise-pack, sphere.rs): the same bits on every platform."""

import numpy as np

from placewise.constants.earth import MEAN_RADIUS_KM

from ._arrays import elementwise, out
from .distances import _pairwise


def initial_bearing(lat1, lon1, lat2, lon2):
    """Heading at the start of the great circle from point 1 to point 2: 0 = north, 90 = east;
    0 for the same place twice, NaN for an invalid point."""
    from placewise import _core

    return _pairwise(_core.initial_bearing, lat1, lon1, lat2, lon2)


def final_bearing(lat1, lon1, lat2, lon2):
    """Heading on arrival at point 2 (differs from the initial one except along meridians and the equator)."""
    return out((np.asarray(initial_bearing(lat2, lon2, lat1, lon1)) + 180.0) % 360.0)


def destination(lat, lon, bearing, distance_km, radius_km=MEAN_RADIUS_KM):
    """(lat, lon) reached by travelling distance_km from (lat, lon) along the initial bearing
    (a negative distance: the other way); NaN for an invalid point."""
    from placewise import _core

    return elementwise(_core.destination, (lat, lon, bearing, distance_km), float(radius_km))


def along(lat1, lon1, lat2, lon2, fraction):
    """(lat, lon) at `fraction` (0..1, scalar or array; outside it, beyond either end) of the way
    along the great circle from point 1 to point 2, across poles and the antimeridian too."""
    from placewise import _core

    return elementwise(_core.along, (lat1, lon1, lat2, lon2, fraction))


def midpoint(lat1, lon1, lat2, lon2):
    """Halfway point on the great circle."""
    return along(lat1, lon1, lat2, lon2, 0.5)


def cross_track(lat1, lon1, lat2, lon2, lat3, lon3, radius_km=MEAN_RADIUS_KM):
    """Signed distance in km from point 3 to the great circle through points 1 and 2:
    negative to the left of the direction of travel, positive to the right. NaN where points 1 and
    2 fix no great circle (the same place, or antipodal)."""
    from placewise import _core

    return elementwise(_core.cross_track, (lat1, lon1, lat2, lon2, lat3, lon3), float(radius_km))


def along_track(lat1, lon1, lat2, lon2, lat3, lon3, radius_km=MEAN_RADIUS_KM):
    """Signed distance in km from point 1 along the great circle (1 -> 2) to its closest point to
    point 3: negative when that is behind point 1. NaN as `cross_track`, and where point 3 is a
    pole of the circle, every point of which is then as near."""
    from placewise import _core

    return elementwise(_core.along_track, (lat1, lon1, lat2, lon2, lat3, lon3), float(radius_km))


_COMPASS = {
    4: ["N", "E", "S", "W"],
    8: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
    16: ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"],
}


def compass(bearing, points=8):
    """Compass word for a bearing ("NE"), on a 4-, 8- or 16-point rose; arrays give string arrays."""
    if points not in _COMPASS:
        raise ValueError(f"points must be one of {sorted(_COMPASS)}")
    words = np.array(_COMPASS[points])
    sector = np.rint(np.asarray(bearing, dtype=np.float64) % 360.0 / (360.0 / points)).astype(int) % points
    result = words[sector]
    return str(result) if result.ndim == 0 else result
