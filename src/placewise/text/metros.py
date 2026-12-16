"""Finding metros and city aliases (data: constants.countries.regions and .city_aliases). `find`,
`city_alias`, `any_alias` and `country_alias` are the compiled core's (crates/placewise-search,
reading.rs), over the reference tables every client shares."""

import dataclasses
import functools

from placewise import _core
from placewise.constants._keys import city_key as key
from placewise.constants.countries import CITY_ALIASES, METROS, CityAlias

__all__ = [
    "all_metros",
    "any_alias",
    "city_alias",
    "country_alias",
    "find",
    "is_member_city",
    "key",
    "metro_of",
    "metros_naming",
]


@functools.cache
def _index():
    by_name, by_city_alias, by_city = {}, {}, {}
    for metro in METROS:
        for name in (metro.key, metro.name, *metro.aliases):
            by_name[key(name)] = metro
        for alias, city in metro.city_aliases.items():
            by_city_alias[key(alias)] = CityAlias(city, metro.admin1_of(city), metro.country, metro)
        for city, code in metro.cities.items():
            by_city[(key(city), metro.country, code)] = metro
    for alias, entry in CITY_ALIASES.items():
        metro = entry.metro or by_city.get((key(entry.city), entry.country, entry.admin1))
        by_city_alias[key(alias)] = dataclasses.replace(entry, metro=metro) if metro else entry
    naming = {}  # city key -> metros listing a city of that name, in by_city order
    for (name, _, _), metro in by_city.items():
        naming.setdefault(name, []).append(metro)
    return {m.key: m for m in METROS}, by_name, by_city_alias, by_city, naming


def by_id():
    """Every metro, keyed by its short id (shared: don't modify)."""
    return _index()[0]


def all_metros():
    """Every metro, keyed by its short id."""
    return dict(_index()[0])


@functools.lru_cache(maxsize=1 << 12)
def find(text):
    """The metro a name or alias means ("Greater Toronto Area", "gtha", "S.F. Bay Area"), or None."""
    found = _core.metro_key(text) if text else None
    return by_id()[found] if found is not None else None


def city_alias(text):
    """The CityAlias for another name of a city ("NYC", "Bangalore", "SF", "PDX"), or None. Codes
    that keep their own meaning alone ("CAN" is Canada, not Guangzhou's airport) are left out."""
    return _alias(text, False) if text else None


def any_alias(text):
    """The CityAlias for any other name of a city, codes that keep their own meaning included
    ("CAN" -> Guangzhou), or None: for telling a code written next to its own city."""
    return _alias(text, True) if text else None


@functools.lru_cache(maxsize=1 << 12)
def _alias(text, codes):
    found = _core.city_alias(text, codes)
    if found is None:
        return None
    city, admin1, country, metro, kind, reads_as = found
    return CityAlias(city, admin1, country, by_id()[metro] if metro else None, kind, reads_as)


def country_alias(text):
    """The alpha-2 code of a country's former name ("Zaire" -> "CD"), or None."""
    return _core.country_alias(text) if text else None


def metro_of(city, country, admin1):
    """The metro listing this city in this country and admin1, or None."""
    if not city or not country or not admin1:
        return None
    return _index()[3].get((key(city), country, admin1))


def metros_naming(city):
    """Metros listing a city of this name in any admin1 (for matching a city given without one)."""
    return list(_index()[4].get(key(city), ()))


def is_member_city(text):
    """Is this a city some metro lists (so noise words like "Greater" in it are part of the name)?"""
    return key(text) in _index()[4]
