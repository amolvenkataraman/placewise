"""Reverse geocoding: the places a person would name for a point.

    from placewise.engine import Geocoder, lookup

    lookup(43.6426, -79.3871).label             # "Toronto, Ontario, Canada"
    geo = Geocoder(packs=[world, us, ca])       # or the store's world and country packs by default
    geo.lookup_many(lats, lons)                 # vectorised, one Result per point

Rules and their constants: placewise.engine.geocoder (the steps), placewise.engine.naming (the
country packs' names, docs/naming.md), placewise.constants.lookup and placewise.constants.naming.
"""

import threading

from .geocoder import Geocoder

__all__ = ["Geocoder", "default_geocoder", "lookup", "lookup_area"]

_default = None
_lock = threading.Lock()


def _make_default():
    """The user's configuration (placewise.toml, environment) and override files apply."""
    from placewise.config import load_settings
    from placewise.overrides import load_overrides

    settings = load_settings()
    return Geocoder(settings=settings, overrides=load_overrides(settings=settings))


def default_geocoder():
    """The Geocoder `lookup` and `placewise.find` use, created on first call from the user's
    settings and overrides (which may download the world pack, unless the data mode is locked;
    in auto mode, lookups and searches fetch the packs they need, placewise.store.operations.ondemand)."""
    global _default
    if _default is None:
        with _lock:
            if _default is None:
                _default = _make_default()
    return _default


def lookup(lat, lon, *, worldview=None, near=True, altitude_m=None, languages=None):
    """Geocoder.lookup on the default Geocoder (default_geocoder)."""
    return default_geocoder().lookup(
        lat, lon, worldview=worldview, near=near, altitude_m=altitude_m, languages=languages
    )


def lookup_area(south=None, west=None, north=None, east=None, *, polygon=None, worldview=None, near=True,
                languages=None):  # fmt: skip
    """Geocoder.lookup_area on the default Geocoder (default_geocoder)."""
    return default_geocoder().lookup_area(
        south, west, north, east, polygon=polygon, worldview=worldview, near=near, languages=languages
    )
