"""Web Mercator (EPSG:3857), the projection of web map tiles. Computed in Rust (geocoordinates,
through crates/placewise-py, geo/frames.rs)."""

from placewise import _core

from .._arrays import elementwise


def to_web_mercator(lat, lon):
    """EPSG:3857 (x, y) metres. Latitude is clamped to the projection's limit (about 85.05
    degrees); 180 gives x = pi * a, and a longitude beyond it is brought into range. NaN for an
    invalid point."""
    return elementwise(_core.to_web_mercator, (lat, lon))


def from_web_mercator(x, y):
    """(lat, lon) of EPSG:3857 metres; NaN off the square map (beyond pi * a)."""
    return elementwise(_core.from_web_mercator, (x, y))
