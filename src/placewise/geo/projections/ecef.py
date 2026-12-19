"""Earth-centred, Earth-fixed (ECEF) coordinates on WGS84 and local east-north-up frames: to and
from ECEF, between ECEF and a local frame, and azimuth, elevation and range between two points.
Computed in Rust (geocoordinates, through crates/placewise-py, geo/frames.rs); NaN for what is no
point."""

from placewise import _core

from .._arrays import elementwise


def to_ecef(lat, lon, h_m=0):
    """Earth-centred, Earth-fixed (x, y, z) in metres; h_m is height above the ellipsoid."""
    return elementwise(_core.to_ecef, (lat, lon, h_m))


def from_ecef(x, y, z):
    """(lat, lon, h_m) from ECEF metres, exact everywhere including deep inside the Earth."""
    return elementwise(_core.from_ecef, (x, y, z))


def ecef_to_enu(x, y, z, lat0, lon0, h0=0):
    """(east, north, up) metres of an ECEF point relative to the observer at (lat0, lon0, h0)."""
    return elementwise(_core.ecef_to_enu, (x, y, z, lat0, lon0, h0))


def enu_to_ecef(east, north, up, lat0, lon0, h0=0):
    """ECEF (x, y, z) metres of a point given as (east, north, up) from (lat0, lon0, h0)."""
    return elementwise(_core.enu_to_ecef, (east, north, up, lat0, lon0, h0))


def aer(lat0, lon0, h0, lat, lon, h):
    """(azimuth_deg from north, elevation_deg above the observer's horizon, slant_range_m) of
    (lat, lon, h) seen from (lat0, lon0, h0); heights in metres above the ellipsoid."""
    return elementwise(_core.aer, (lat0, lon0, h0, lat, lon, h))
