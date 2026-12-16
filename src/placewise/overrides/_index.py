"""Which rules can change an answer: the compiled core's index over the rules
(crates/placewise-engine, `overrides::index`), so `apply` runs only those. Areas become boxes on
a grid, ids and country areas are looked up in the answer, and a rule that may add a place runs
the later rules waiting on its id. These helpers expose its pieces for the tests."""

from placewise import _core
from placewise.model.overrides import RULE_TYPES

_TYPE_NAMES = {rule_type: name for name, rule_type in RULE_TYPES.items()}


def _circle_boxes(lat, lon, km):
    """Boxes (south, west, north, east) holding every point within `km` (haversine) of (lat, lon),
    or None for "anywhere"."""
    return _core.override_circle_boxes(float(lat), float(lon), float(km))


def introduced_ids(rule):
    """Ids of places a rule may put into an answer."""
    return set(_core.override_introduced_ids(_TYPE_NAMES[type(rule)], rule.to_dict(), rule.origin))
