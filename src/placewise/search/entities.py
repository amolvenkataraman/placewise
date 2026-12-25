"""Entities from ranked candidates, built by the compiled core (placewise._core.Entities,
crates/placewise-search/src/entities.rs): the place (id, name, kind, codes, aliases, names), its
point, box, radius and (on request) outline, and where it is (city, region, country), looked up
for all results at once and cached there. Every client builds them the same way (the wasm build
too). The contexts' full reverse lookups are the core's as well, with the Geocoder's override
rules applied there (placewise_engine::overrides); this module hands the core the compiled
rules, their renames and added places, and, for an override hook only Python can run, the
Geocoder's own lookups.

Context comes from reverse lookup's country and admin1 rules on the default worldview, and from the
Geocoder's full reverse lookup when another worldview applies or a city is wanted (neighbourhoods,
postal codes, airports, landmarks). Either way it carries how each part was found (Result.matches)
and which of country and region are unsure: not inside the polygon, or near another one's coarse
border (constants.search.CONTEXT_BORDER_KM)."""

import json

from placewise.model import Entity

__all__ = ["added", "compiled_rules", "entities", "lookups", "seen"]


def _match(m):
    return None if m is None else (m.relation.value, m.distance_km, m.derived, m.accuracy)


def seen(result):
    """What the core reads of a reverse lookup Result for an Entity's context: (city, its match,
    region, its match, admin1 code, country code, its match, admin1 source, label, disputed as JSON or "")."""
    city = result.city or result.locality
    admin1 = result.admin1
    code = admin1.codes.get("iso", "").partition("-")[2] if admin1 else ""
    matches = result.matches
    return (
        city.name if city else None,
        _match(matches.get("city" if result.city else "locality")) if city else None,
        admin1.name if admin1 else None,
        _match(matches.get("admin1")) if admin1 else None,
        code or None,
        result.cc,
        _match(matches.get("country")) if result.cc else None,
        result.sources.get("admin1", ""),
        result.label or "",
        json.dumps(result.disputed.to_dict()) if result.disputed else "",
    )


def compiled_rules(overrides):
    """(the compiled rules the core applies to its context lookups, whether Python must look
    the points up instead): the rules of an OverrideEngine run in the core; an override hook
    (any other object with `apply`) runs only in Python."""
    from placewise.overrides import OverrideEngine

    if overrides is None:
        return None, False
    if isinstance(overrides, OverrideEngine):
        return overrides._compiled(), False
    return None, True


def lookups(geocoder, languages):
    """Full reverse lookups for an override hook the core can't run: (lat, lon, view,
    everything) -> seen tuples, the Geocoder's Results under worldview `view` (empty: the
    default)."""

    def run(lat, lon, view, everything):
        worldview = list(view) or None
        if everything:
            results = geocoder.lookup_many(lat, lon, worldview=worldview, near=False, languages=languages)
        else:
            results = geocoder._lookup_places(lat, lon, worldview=worldview, languages=languages)
        return [seen(r) for r in results]

    return run


def entities(text):
    """Entities from the core's JSON (`Entity.to_dict()` each)."""
    return [Entity.from_dict(d) for d in json.loads(text)]


def added(rule):
    """An Entity for a place an override rule adds (it has no pack row)."""
    from placewise import _core

    point = rule.point
    kind = getattr(rule.kind, "value", rule.kind)
    text = _core.Entities.added(rule.id, rule.name, str(kind), point.lat, point.lon, float(rule.radius_m))
    return Entity.from_dict(json.loads(text))
