"""Grid codes: geohash, web-map tiles (the z/x/y scheme of OSM and most tile servers) and quadkeys.
Computed in Rust (geocoordinates, through crates/placewise-py, geo/cells.rs)."""

from functools import partial

import numpy as np

from placewise import _core

from ._arrays import elementwise


def geohash_encode(lat, lon, precision=10):
    """Geohash of a point, 1 to 12 characters long (10 is about 1 m); arrays give string arrays."""
    return strings(_core.geohash_encode, lat, lon, precision)


def geohash_decode(code):
    """(lat, lon, lat_error, lon_error): the cell centre and its half-sizes in degrees."""
    return _core.geohash_decode(code)


def tile(lat, lon, zoom):
    """(x, y) of the web-map tile containing the point at a zoom level, 0 to 30; arrays give int
    arrays. Points beyond the map's edge (about 85.05 degrees) are in its first or last row."""
    return elementwise(_core.tile, (lat, lon), zoom)


def tile_bounds(x, y, zoom):
    """(south, west, north, east) of a web-map tile."""
    return _core.tile_bounds(x, y, zoom)


def quadkey(x, y, zoom):
    """Bing-style quadkey of a tile: one digit per zoom level."""
    return _core.quadkey(x, y, zoom)


def from_quadkey(key):
    """(x, y, zoom) of a quadkey."""
    return _core.from_quadkey(key)


def strings(encode, lat, lon, *options):
    """The codes `encode` of the compiled module gives points: a str, or an array of them."""
    return elementwise(partial(_as_array, encode), (lat, lon), *options)


def _as_array(encode, *given):
    return np.array(encode(*given), dtype=str)
