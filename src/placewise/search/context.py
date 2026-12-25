"""Context from outside the query text: country=, admin1=, near= (+ radius_km=), bbox=,
within=, kinds=, checked and normalised here; the compiled search combines them with the context
written in the text ("Paris, TX"), arguments winning when the two disagree, and filters by them
(with strict=False they only push a place down).

`Where` answers, for many points at once, the country (alpha-2) and admin1 code and name each is
in, by reverse lookup's country and admin1 rules on the de facto view (the compiled core does the
same for Entities' context, crates/placewise-search/src/entities.rs)."""

from dataclasses import dataclass

import numpy as np

from placewise import _core
from placewise.constants import lookup as lookup_const


@dataclass(frozen=True, slots=True)
class Context:
    """The caller's context, normalised. `countries` alpha-2 codes; `admin1` (country or None,
    code) pairs; `kinds` PLACE_KINDS indexes; `within` a polygon test or None."""

    countries: frozenset[str] = frozenset()
    admin1: tuple[tuple[str | None, str], ...] = ()
    near: tuple[float, float] | None = None
    radius_km: float | None = None
    bbox: tuple[float, float, float, float] | None = None
    within: object = None  # the compiled place; callable (lat, lon arrays) -> bool array
    kinds: frozenset[int] | None = None
    strict: bool = True

    @property
    def needs_where(self):
        return bool(self.countries or self.admin1)


def countries_of(country):
    """Alpha-2 codes for a country argument: a code, name or alias, or a list of them (the
    compiled core's rules and messages, crates/placewise-search, args.rs)."""
    if country is None:
        return frozenset()
    items = [country] if isinstance(country, str | int) else list(country)
    return frozenset(_core.countries_of([(_country_text(i), repr(i)) for i in items]))


def _country_text(item):
    """The text placewise.world.country reads for an item: numbers as three digits."""
    if isinstance(item, int) and not isinstance(item, bool):
        return f"{item:03d}"
    return str(item).strip()


def admin1_of(admin1, countries=frozenset()):
    """(country or None, code) pairs for an admin1 argument: "TX", "Texas", "US-TX", "Ontario"."""
    if admin1 is None:
        return ()
    items = [admin1] if isinstance(admin1, str) else list(admin1)
    return tuple(_core.admin1_of([(str(i), repr(i)) for i in items], set(countries)))


def kinds_of(kinds):
    """PLACE_KINDS indexes for a kinds argument ("city", "park", PlaceKind.WATER, a list ...)."""
    if kinds is None:
        return None
    items = [kinds] if isinstance(kinds, str) or not hasattr(kinds, "__iter__") else list(kinds)
    return frozenset(_core.kinds_of([(str(getattr(i, "value", i)), repr(i)) for i in items]))


class Where:
    """Country and admin1 of points as reverse lookup has them on the de facto view (the engine's
    Admin): the containing polygons, or, just off a coast, the nearest within the territorial sea
    (Natural Earth's 1:10m coast misses many harbour and waterfront points). Empty without layers."""

    def __init__(self, admin, lat, lon):
        n = len(lat)
        self.admin, self.lat, self.lon, self._a = admin, lat, lon, None
        self.country = np.full(n, None, dtype=object)
        self.admin1 = np.full(n, None, dtype=object)
        self.admin1_name = np.full(n, None, dtype=object)
        if not n or admin.countries is None:
            return
        a = self._a = {}
        admin.answer(a, np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64), _DE_FACTO)
        self.country[:] = admin.iso2_of_view(a)
        aidx = a["aidx"]
        hit = aidx >= 0
        if hit.any():
            self.admin1[hit] = admin.admin1.column("code")[aidx[hit]]
            self.admin1_name[hit] = admin.admin1.column("name")[aidx[hit]]
        for i, (code, name) in a["own"].items():
            self.admin1[i], self.admin1_name[i] = code, name
        for arr in (self.country, self.admin1, self.admin1_name):
            arr[arr == ""] = None

    def pairs(self):
        return zip(self.country, self.admin1, strict=True)


_DE_FACTO = (lookup_const.DE_FACTO,)
