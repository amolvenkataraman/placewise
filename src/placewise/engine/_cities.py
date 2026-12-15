"""GeoNames cities: the provisional city score, the time zone and the notable cities nearby.

- city: among GeoNames cities within CITY_RADIUS_KM, the best population**ALPHA / (km + D0), halved
  for a city in another admin1 and never a city of another country (a disputed area's claimants
  all count as its country). Country packs name the locality and city by boundaries instead where
  they can (placewise.engine.naming); this score is the fallback and the rest of the world's answer.
- tz: where no timezones polygon answered (placewise.engine._timezones, a["tz_zone"]), the zone of
  the nearest city of the same country. An approximation: it can be wrong in sparse areas crossed
  by a zone line.
- notable: cities of NOTABLE_POPULATION+ near each point, for Result.near.
"""

import numpy as np

from placewise.constants import lookup as const
from placewise.packs import once


class Cities:
    """The cities layer's per-row table and the vectorised answer (the compiled engine's
    cities.rs); `inside` and `table` serve the naming rules."""

    def __init__(self, layers, admin, engine):
        self.layers = layers
        self.admin = admin
        self._engine = engine
        self.layer = layers.layer(const.CITIES)
        self._inside = {}  # layer key -> per city row, the feature containing it (-2: not asked yet)

    @once
    def table(self):
        layer = self.layer
        n, f = layer.count, layer.fields
        pop = np.asarray(layer.column("population"), dtype=np.float64) if "population" in f else np.zeros(n)
        codes = layer.column("feature_code") if "feature_code" in f else np.full(n, "", dtype=object)
        return {
            "population": pop,
            "feature_code": codes,
            "tz": layer.column("timezone") if "timezone" in f else None,
        }

    def inside(self, key, rows):
        """The feature of polygon layer `key` that each city row's point lies in (-1: none),
        asked once per city and layer."""
        layer = self.layers.layer(key)
        cache = self._inside.get(key)
        if cache is None:
            cache = self._inside[key] = np.full(self.layer.count, -2, dtype=np.int64)
        rows = np.asarray(rows, dtype=np.int64)
        todo = np.unique(rows[cache[rows] == -2])
        if len(todo):
            cache[todo] = layer.query(self.layer.lat[todo], self.layer.lon[todo])
        return cache[rows]

    # -- the vectorised answer --------------------------------------------------------------------

    def answer(self, a, lat, lon, near, near_km, k_notable):
        """Fill a["city", "city_km", "tz", "notable", "notable_km", "local", "local_km"]; local are
        each land point's CITY_CANDIDATES nearest cities (any feature code), for the naming rules."""
        n = len(lat)
        zone = a.get("tz_zone")
        need = np.ones(n, dtype=bool) if zone is None else zone == None  # noqa: E711
        found = self._engine.cities(
            np.ascontiguousarray(lat, dtype=np.float64), np.ascontiguousarray(lon, dtype=np.float64),
            bool(near), float(near_km), int(k_notable), a["cidx"], a["view"], a["aidx"], a["foreign"],
            np.ascontiguousarray(need, dtype=bool),
        )  # fmt: skip
        a["city"], a["city_km"], a["tz"] = found["city"], found["city_km"], found["tz"]
        k = const.CITY_CANDIDATES
        a["local"], a["local_km"] = found["local"].reshape(n, k), found["local_km"].reshape(n, k)
        a["notable"] = found["notable"].reshape(n, k_notable)
        a["notable_km"] = found["notable_km"].reshape(n, k_notable)
