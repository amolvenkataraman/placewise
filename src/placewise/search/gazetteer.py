"""Location search with packs: a `Gazetteer` (placewise.text) over forward search, so
`parse_location` confirms cities and returns their places (point, box, id) when packs are open.

    from placewise.text import parse_location
    parse_location("Hybrid - Mississauga, ON", SearchGazetteer())   # part.place.point ...
"""

import re

from placewise.constants import search as const
from placewise.constants._keys import city_key, key

_CITY_KINDS = ("locality", "sublocality", "borough")


class SearchGazetteer:
    """`match(city, country_iso2, admin1_code) -> Place | None`: the most prominent settlement of
    exactly that name (or alias) in that country and admin1. `admin1_name(country_iso2, code)`: the
    name of a first-level subdivision the packs have ("DE", "BW" -> "Baden-Württemberg").
    `admin1_named(country_iso2, text)`: the code of the subdivision `text` names or abbreviates
    ("AU", "Queensland" -> "QLD"; "Guangdong Province", "NSW", "Jal."). `search` is a Search, a
    Geocoder, or anything with the same `find` and `get` (a cached or remote geocoder); default:
    the default Geocoder's. Answers are cached (location strings repeat)."""

    def __init__(self, search=None, cache_size=const.REVERSE_CACHE_SIZE):
        if search is not None and not hasattr(search, "context") and hasattr(search, "search"):
            search = search.search  # a Geocoder
        self._search = search
        self._cache = {}
        self._admin1 = {}
        self._named = {}
        self._region_names = {}  # (country, admin1 code) -> the region name a confirmed city gave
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

    def admin1_named(self, country_iso2, text):
        """The packs' code for the first-level subdivision of a country that `text` names, by name,
        alias, code or abbreviation ("Guangdong Province", "County Dublin", "NSW", "Jal."), or None."""
        if not country_iso2 or not text or not text.strip():
            return None
        k = (country_iso2.upper(), key(text))
        found = self._named.get(k, _MISSING)
        if found is not _MISSING:
            return found
        entity = None
        for query in dict.fromkeys((text, _bare_subdivision(text))):
            if query and (entity := self._admin1_search(k[0], query, text)) is not None:
                break
        code = None if entity is None else (entity.place.codes or {}).get("admin1")
        if code:
            _put(self._admin1, (k[0], code.upper()), entity, self._size)
        _put(self._named, k, code, self._size)
        return code

    def _admin1_search(self, country_iso2, query, text):
        """The admin1 entity `query` names exactly (or `text` abbreviates), or None."""
        try:
            found = self.search.find(query, limit=3, country=country_iso2, kinds=("admin1",))
        except ValueError:
            return None
        wanted = {key(text), key(query), _bare_subdivision(key(text))}
        letters = _LETTERS.sub("", text).upper()
        for entity in found:
            place = entity.place
            names = {key(n) for n in (place.name, *place.aliases)}
            names |= {_bare_subdivision(n) for n in names}
            codes = {str(v).upper() for k, v in (place.codes or {}).items() if k in ("admin1", "code")}
            dotted = text.strip().endswith(".") and len(letters) >= 3  # "Jal.", "Coah."
            if (
                wanted & names
                or (letters in codes and letters.isalpha() and text.strip().upper() == text.strip())
                or (dotted and any(n.upper().replace(" ", "").startswith(letters) for n in names))
            ):
                return entity
        return None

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
                code = (p.codes or {}).get("iso2"), (p.codes or {}).get("admin1")
                if all(code) and found[0].region:
                    _put(self._region_names, (code[0].upper(), code[1].upper()), found[0].region, self._size)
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
        if entity is None and (region := self._region_names.get(k)) is not None:
            # packs whose admin1 ids aren't ISO ("ne:AUS-2654"): find it by the name a city of it gave
            found = self._admin1_search(k[0], region, region)
            if found is not None and str((found.place.codes or {}).get("admin1", "")).upper() == k[1]:
                entity = found
        if entity is None:
            return None  # not cached: a city found later may name it
        _put(self._admin1, k, entity, self._size)
        return entity


_MISSING = object()
_LETTERS = re.compile(r"[^A-Za-z]")
# words a subdivision's name is written with or without: "Guangdong Province", "County Dublin"
_SUBDIVISION_WORDS = re.compile(
    r"^(?:county|province of|state of|federal territory of|region of)\s+|"
    r"\s+(?:province|state|region|county|prefecture|voivodeship|governorate|oblast|department|district)$"
)


def _bare_subdivision(text):
    """A subdivision's name without the word saying what it is, keyed: "guangdong", "dublin"."""
    return _SUBDIVISION_WORDS.sub("", key(text)) if text else text


def _put(cache, k, value, size):
    if len(cache) >= size:
        cache.clear()
    cache[k] = value


def _alias_keys(entity):
    return {city_key(a.name) for a in entity.alternates}
