"""Reading and writing coordinates: free text, map-site URLs, EXIF rationals and degrees x 1e7 in;
DMS or decimal text out. WGS84 degrees, (lat, lon) order."""

import math

import numpy as np

from ._arrays import as_floats, out, wrap_lon

_NUMBERS = (float, int)  # validate's fast path; bool is an int, and numpy's float64 a float


def parse(text):
    """(lat, lon) from free text or a map URL: "43.64, -79.39", "43.64°, -79.39°",
    "43°38′33.2″N 79°23′13.4″W", "N 43° 38.55′ W 79° 23.22′", "43.64N 79.39W", Google Maps or
    OpenStreetMap links. Hemisphere letters decide which value is which when present.
    Raises ValueError for anything ambiguous or out of range. Read by the compiled core
    (crates/placewise-search, coords.rs), as every client reads it."""
    from placewise import _core

    return _core.parse_coordinates(str(text))


def from_e7(lat_e7, lon_e7):
    """Degrees from integer degrees x 1e7 (as in Google Takeout location history)."""
    lat, lon = as_floats(lat_e7, lon_e7)
    return out(lat / 1e7), out(lon / 1e7)


def from_exif(dms, ref):
    """Degrees from EXIF GPS values: three (numerator, denominator) rationals (or plain numbers)
    for degrees, minutes, seconds, and the "N"/"S"/"E"/"W" reference."""
    d, m, s = (v[0] / v[1] if isinstance(v, tuple | list) else float(v) for v in dms)
    value = d + m / 60 + s / 3600
    return -value if ref.upper() in ("S", "W") else value


def format_dms(lat, lon, decimals=1):
    """'43°38′33.2″N 79°23′13.4″W' for one point, with seconds rounded to `decimals` places."""
    return f"{_dms(lat, 'NS', decimals)} {_dms(lon, 'EW', decimals)}"


def format_decimal(lat, lon, places=6):
    """'43.642566, -79.387057' for one point (6 places is about 0.1 m)."""
    return f"{lat:.{places}f}, {lon:.{places}f}"


def normalize_lon(lon):
    """Longitude wrapped into [-180, 180)."""
    return out(wrap_lon(lon))


def validate(lat, lon):
    """Raise ValueError unless every lat is in [-90, 90] and every lon in [-180, 180], all finite."""
    if isinstance(lat, _NUMBERS) and isinstance(lon, _NUMBERS):
        # plain numbers (numpy's float64 is a float too): the same checks without making arrays
        lat, lon = float(lat), float(lon)
        if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:  # False for NaN
            return
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ValueError("coordinates must be finite")
        raise ValueError("latitude must be within ±90 and longitude within ±180")
    lat, lon = as_floats(lat, lon)
    if not (np.all(np.isfinite(lat)) and np.all(np.isfinite(lon))):
        raise ValueError("coordinates must be finite")
    if np.any(np.abs(lat) > 90) or np.any(np.abs(lon) > 180):
        raise ValueError("latitude must be within ±90 and longitude within ±180")


def _dms(value, hemispheres, decimals):
    scale = 10**decimals
    units = round(abs(value) * 3600 * scale)  # integer arithmetic so rounding carries into minutes/degrees
    deg, rem = divmod(units, 3600 * scale)
    minutes, rem = divmod(rem, 60 * scale)
    seconds = rem / scale
    hemisphere = hemispheres[0] if value >= 0 else hemispheres[1]
    return f"{deg}°{minutes:02d}′{seconds:0{3 + decimals}.{decimals}f}″{hemisphere}"
