"""Time zones from the zones the packs give their admin units (packbuild/timezones.py,
docs/naming.md, "Time zones"), answered by the compiled engine (crates/placewise-engine,
timezones.rs).

For every point on land or within the territorial sea (country known), in this order:

1. worldview: where the worldview reports the point in another country than the one administering
   it, and that country has one zone, that zone (rule "worldview");
2. country packs (usa, can ...), on ground whose data agrees, in that pack's country: a shape of
   its `timezones` layer containing the point, else the `tz` of the finest unit the naming rules
   found it inside (a county, a census subdivision; rule "polygon"); a point inside none of those
   (a few by the shore), the first coarser unit containing it with a zone (division, province);
3. the world pack: the point's own unit, found through the admin answer already made (a shape of
   its country containing it, else its admin-1 unit's zone, else its country's), so the zone nests
   exactly in the country and admin-1 answers (rule "polygon", or "offshore" when the country is
   the one within TERRITORIAL_KM).

A unit whose zone lists several zones is split along a line the packs don't draw: the nearest
GeoNames city inside that unit whose zone is one of them decides (rule "split"), else its first
zone. A unit with no zone (tzdb records none) is left to the next rule. Points left without a zone
keep the nearest-city rule (placewise.engine._cities, "world/cities:nearest"); far at sea
(beyond the territorial sea) the Result takes the nautical zone of the longitude (nautical.py).
Result.sources names the pack's `timezones` ("world/timezones:polygon"), whichever layer holds the
zone. Packs built before the zones moved onto the admin layers carry them as a `timezones` layer
of polygons copying each unit's outline; the engine reads those as it did then.

Fills a["tz_zone"] (zone or None per point) and a["tz_source"] ("world/timezones:polygon" ...).
"""

import numpy as np


class Timezones:
    def __init__(self, engine):
        self._engine = engine

    def __bool__(self):
        return self._engine.has_timezones()

    def answer(self, a, lat, lon, work=()):
        """`work`: the naming rules' (rule, points, state), whose units hold the country packs' zones."""
        units = [
            (rule.country, np.asarray(pts, dtype=np.int64), np.asarray(rule.tz_rows(state), dtype=np.int64))
            for rule, pts, state in work
            if hasattr(rule, "tz_rows")
        ]
        zone, source = self._engine.timezones(
            np.ascontiguousarray(lat, dtype=np.float64), np.ascontiguousarray(lon, dtype=np.float64),
            a["cidx"], a["cmode"].tolist(), a["view"], a["aidx"], a["foreign"], units,
        )  # fmt: skip
        a["tz_zone"], a["tz_source"] = np.array(zone, dtype=object), np.array(source, dtype=object)
