"""UTM, UPS and MGRS on WGS84 (the rules are in the package's docstring), computed in Rust
(geocoordinates, through crates/placewise-py, geo/grids.rs): the same bits on every platform."""

import numpy as np

from placewise import _core
from placewise.constants import utm as _g

from .._arrays import elementwise, out

_STANDARD = -1  # the zone the standard rule picks, for _core.to_grid; 0 is UPS


def to_utm(lat, lon, zone=None):
    """(zone, hemisphere "N"/"S", easting_m, northing_m). The zone follows the standard rule,
    including the Norway (32V) and Svalbard (31X-37X) exceptions, unless `zone` forces one, up to 30
    degrees from its central meridian. Raises ValueError outside -80 <= lat < 84, where UPS applies
    (see `to_utm_ups`)."""
    if not np.all(_in_utm(lat)):
        raise ValueError(
            f"UTM covers latitudes {_g.UTM_MIN_LAT:g} <= lat < {_g.UTM_MAX_LAT:g}; "
            "use to_ups or to_utm_ups for the polar caps (UPS)"
        )
    return _to_grid(lat, lon, np.int64(_STANDARD) if zone is None else _zones(zone))


def from_utm(zone, hemisphere, easting, northing):
    """(lat, lon) of a UTM coordinate; hemisphere is "N" or "S" (any case). Raises ValueError for a
    position outside the hemisphere's part of UTM, or over 30 degrees from the central meridian."""
    return _from_grid(_zones(zone), hemisphere, easting, northing)


def to_ups(lat, lon):
    """(hemisphere, easting_m, northing_m) in Universal Polar Stereographic, the grid for
    lat >= 84 and lat <= -80. Raises ValueError elsewhere."""
    return _to_grid(lat, lon, np.int64(0))[1:]


def from_ups(hemisphere, easting, northing):
    """(lat, lon) of a UPS coordinate; hemisphere is "N" or "S" (any case). Raises ValueError for a
    position outside the polar cap."""
    return from_utm_ups(0, hemisphere, easting, northing)


def to_utm_ups(lat, lon):
    """(zone, hemisphere, easting_m, northing_m) in whichever grid is standard for the point:
    UTM for -80 <= lat < 84, otherwise UPS with zone 0."""
    return _to_grid(lat, lon, np.where(_in_utm(lat), np.int64(_STANDARD), np.int64(0)))


def from_utm_ups(zone, hemisphere, easting, northing):
    """(lat, lon) from a UTM coordinate, or a UPS one when zone is 0."""
    return _from_grid(_zones(zone, allow_ups=True), hemisphere, easting, northing)


def to_mgrs(lat, lon, precision=5):
    """MGRS reference such as "17TPJ3008733442", with `precision` digits per axis (0 = the
    100 km square, 5 = 1 m). Digits are truncated, not rounded, so the reference names the
    cell containing the point. Arrays give an array of strings."""
    if isinstance(precision, bool) or not isinstance(precision, (int, np.integer)) or not 0 <= precision <= 5:
        raise ValueError("precision must be an integer from 0 (100 km) to 5 (1 m)")
    return elementwise(lambda *p: np.array(_core.to_mgrs(*p), dtype=str), (lat, lon), int(precision))


def from_mgrs(text, centre=True):
    """(lat, lon) of an MGRS reference's cell: its centre by default (of the part inside its zone
    and band, where they cut the square), or the whole square's south-west corner with centre=False.
    Spaces and lowercase are fine; 0 to 5 digits per axis; polar A/B/Y/Z references decode via UPS.
    Raises ValueError for anything malformed or that names no place (e.g. a row outside its band)."""
    return _core.from_mgrs(str(text), centre)


def _to_grid(lat, lon, zone):
    zone, easting, northing = elementwise(_core.to_grid, (lat, lon), typed=(zone,))
    hemisphere = np.where(np.broadcast_to(np.asarray(lat) >= 0, np.shape(zone)), "N", "S")
    return zone, out(hemisphere), easting, northing


def _from_grid(zone, hemisphere, easting, northing):
    return elementwise(_core.from_grid, (easting, northing), typed=(zone, _north(hemisphere)))


def _in_utm(lat):
    lat = np.asarray(lat, dtype=np.float64)
    return (lat >= _g.UTM_MIN_LAT) & (lat < _g.UTM_MAX_LAT)


def _zones(zone, allow_ups=False):
    arr = np.asarray(zone)
    low = 0 if allow_ups else 1
    if arr.dtype.kind not in "iu" or np.any((arr < low) | (arr > 60)):
        raise ValueError(f"UTM zone must be an integer {low}-60, got {zone!r}")
    return arr.astype(np.int64)


def _north(hemisphere):
    h = np.char.upper(np.asarray(hemisphere, dtype=str))
    if np.any((h != "N") & (h != "S")):
        raise ValueError(f'hemisphere must be "N" or "S", got {hemisphere!r}')
    return h == "N"
