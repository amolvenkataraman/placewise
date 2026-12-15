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
    """The cities layer's per-row table, for the Results' time zones; the compiled engine
    answers the score, zone and notable cities (crates/placewise-engine, cities.rs)."""

    def __init__(self, layers):
        self.layers = layers
        self.layer = layers.layer(const.CITIES)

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
