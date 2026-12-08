"""Location search with packs: a `Gazetteer` (placewise.text) over forward search, so
`parse_location` confirms cities and returns their places (point, box, id) when packs are open.

    from placewise.text import parse_location
    parse_location("Hybrid - Mississauga, ON", SearchGazetteer())   # part.place.point ...
"""

from placewise.constants import search as const
from placewise.constants._keys import city_key

_CITY_KINDS = ("locality", "sublocality", "borough")


class SearchGazetteer:
    """`match(city, country_iso2, admin1_code) -> Place | None`: the most prominent settlement of
    exactly that name (or alias) in that country and admin1. `admin1_name(country_iso2, code)`: the
    name of a first-level subdivision the packs have ("DE", "BW" -> "Baden-Württemberg").
    `search` is a Search, a Geocoder, or anything with the same `find` and `get` (a cached or
    remote geocoder); default: the default Geocoder's. Answers are cached (location strings
    repeat)."""

    def __init__(self, search=None, cache_size=const.REVERSE_CACHE_SIZE):
        if search is not None and not hasattr(search, "context") and hasattr(search, "search"):
            search = search.search  # a Geocoder
        self._search = search
        self._cache = {}
        self._admin1 = {}
        self._size = cache_size

    @property
    def search(self):
        if self._search is None:
            from placewise.engine import default_geocoder

            self._search = default_geocoder().search
        return self._search

    def match(self, city, country_iso2=None, admin1_code=None):
        k = (city_key(city), country_iso2, admin1_code)
        found = self._cache.get(k, _MISSING)  # one read: another thread may clear the cache
        if found is not _MISSING:
            return found
        place = self._find(city, k[0], country_iso2, admin1_code)
        if (
            place is None
            and country_iso2
            and admin1_code
            and self._admin1_entity(country_iso2, admin1_code) is None
        ):
            # an admin1 the packs don't have (England, where they hold council areas) can neither
            # confirm nor rule out a city: the country decides
            place = self._find(city, k[0], country_iso2, None)
        _put(self._cache, k, place, self._size)
        return place

    def admin1_name(self, country_iso2, code):
        """The name of the packs' first-level subdivision `code` of a country, or None."""
        if not country_iso2 or not code:
            return None
        entity = self._admin1_entity(country_iso2, code)
        return None if entity is None else entity.place.name

    def _find(self, city, wanted, country_iso2, admin1_code):
        admin1 = f"{country_iso2}-{admin1_code}" if country_iso2 and admin1_code else None
        try:
            found = self.search.find(city, limit=1, country=country_iso2, admin1=admin1, kinds=_CITY_KINDS)
        except ValueError:  # a code the tables don't know: no confirmation
            return None
        if found:
            p = found[0].place
            if wanted in {city_key(p.name), *(city_key(a) for a in p.aliases)} or wanted in _alias_keys(
                found[0]
            ):
                return p
        return None

    def _admin1_entity(self, country_iso2, code):
        k = (country_iso2.upper(), code.upper())
        found = self._admin1.get(k, _MISSING)
        if found is not _MISSING:
            return found
        try:
            entity = self.search.get(f"iso:{k[0]}-{k[1]}")
        except (KeyError, ValueError):
            entity = None
        if entity is not None and entity.place.kind != "admin1":
            entity = None
        _put(self._admin1, k, entity, self._size)
        return entity


_MISSING = object()


def _put(cache, k, value, size):
    if len(cache) >= size:
        cache.clear()
    cache[k] = value


def _alias_keys(entity):
    return {city_key(a.name) for a in entity.alternates}
