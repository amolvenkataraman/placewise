"""Which airport a point is at or near (Result.airport; docs/naming.md, "Airports"), answered by
the compiled engine (crates/placewise-engine, airports.rs).

1. AT: the nearest airport whose AT radius holds the point (constants.lookup.AIRPORT_AT_KM, by the
   airport's OurAirports `type`: 2.5 km large, 1 km medium, 0.5 km small). Any airport counts,
   with or without scheduled service: a point on Begumpet's apron is at Begumpet.
2. Otherwise NEAR: among the airports in reach (NearSettings.airport_large for large airports,
   NearSettings.airport for the others) with scheduled service (NearSettings.airport_scheduled),
   the one with the smallest distance times its size's weight (AIRPORT_WEIGHT): a large airport
   wins unless a smaller one is several times nearer, so a landing seen from Hyderabad's centre is
   HYD, not Begumpet (no scheduled service), and one on the Peninsula is SFO, not San Carlos.

Candidates per point: the AIRPORT_CANDIDATES nearest airports of any size within the smaller
reach, plus the nearest large airport within the larger one (its own index, so a cluster of small
fields can't hide it). Packs without a `type` column read every airport as AIRPORT_DEFAULT_TYPE;
without `scheduled`, every airport as served.
"""

import numpy as np


class Airports:
    def __init__(self, engine):
        self._engine = engine

    def answer(self, a, lat, lon, reach_km, large_km, scheduled_only):
        """Fill a["airport"] (row or -1), a["airport_km"] and a["airport_at"] (bool) per point."""
        a["airport"], a["airport_km"], a["airport_at"] = self._engine.airports(
            np.ascontiguousarray(lat, dtype=np.float64), np.ascontiguousarray(lon, dtype=np.float64),
            float(reach_km), float(large_km), bool(scheduled_only),
        )  # fmt: skip
