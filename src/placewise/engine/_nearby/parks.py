"""Parks and protected areas: the ones a point is inside (Result.within) and the ones near it,
answered by the compiled engine (crates/placewise-engine, parks.rs; the label's park rule is
results/label.rs; the names' rules are park_names.rs); the engine makes the Places too
(results/makers.rs).

Park packs (usa-parks, can-parks, world-parks: docs/parks.md) carry two kinds of layer:

- outlines: polygon layers named `parks*` (one per tier: parks_national, parks_state ...). A park
  may be several rows (parcels, zones) sharing its `park` id; it is one Place.
- points: `park_points`, parks known only by a point and `radius_km` (a circle of the park's
  area, or 0). They are never `within`, only `near` ("in the area of" at distance 0), because
  a circle is not the park's outline.

Rules (constants: placewise.constants.parks; distances: NearSettings.park_tier1..3):

- names: rows named only by a kind of land ("Open Space", "Unknown Park": GENERIC_NAMES) are never
  within or near; the build leaves them out, packs built before it still have them.
- within: every park whose outline contains the point, most significant first: lower tier first,
  then the smaller park (a preserve inside a national park comes before it).
- near: parks the point is not inside whose outline comes within their tier's near distance
  (tier 4, local parks, never: inside only); point parks whose circle does. Nearest first, at most
  MAX_NEAR, listed after the notable cities. The distance is to the outline (or the circle's
  edge, 0 inside it); outlines give no bearing.
- one park, two packs: a point park with the name or an alias (case, accents and spacing aside) of
  an outline park found for the same point is that park, drawn by an outline pack (world-parks has
  Europe's national parks, eur-parks their outlines), so only the outline answers.
"""

from placewise import _core


class Parks:
    """The park layers of a set of packs, registered for their Places. Empty (falsy) when none has any."""

    def __init__(self, packs, layers, engine):
        found = {f"{p.name}/{name}": (p, name) for p in packs for name in p.layers}
        self.keys = []
        for key, _ in engine.park_layers():
            pack, name = found[key]
            layers.add(pack, name)
            self.keys.append(key)

    def __bool__(self):
        return bool(self.keys)


def generic_name(name):
    """Whether a park name only says what kind of land it is ("Open Space", "Unknown Park"):
    placewise.constants.parks.GENERIC_NAMES."""
    return _core.generic_park_name(name)
