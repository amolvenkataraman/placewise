"""What a code or name can mean: the states, provinces and countries a location part reads as."""

import functools
import re
from dataclasses import dataclass

from placewise import _core
from placewise.constants import countries
from placewise.constants._keys import key
from placewise.constants.countries.ambiguous import AMBIGUOUS_CITIES, NAME_CLASHES
from placewise.constants.location_text import AND_NAMES

from .. import regions as _regions


@dataclass(frozen=True, slots=True)
class _Reading:
    country: str
    admin1: str | None = None
    by_name: bool = False  # read from a name ("Ontario"), not a code ("ON")
    india_code: bool = False  # an Indian state code, only good with India in sight


def _admin1_name(country, code):
    table = countries.SUBREGIONS.get(country)
    entry = table.BY_CODE.get(code) if table and code else None
    return entry.name if entry else None


@functools.lru_cache(maxsize=1 << 16)
def _readings(text, upper):
    """Every state, province or country `text` can mean, likeliest first. `upper`: written in
    capitals, which three-letter country codes need ("CAN", "SGP"). Read by the compiled core
    (crates/placewise-search, reading.rs) over the reference tables every client shares."""
    return tuple(_Reading(c, a, by_name=n, india_code=i) for c, a, n, i in _core.readings(text, upper))


_NOT_LETTERS = re.compile(r"[^A-Za-z]")


def readings(text):
    """Every state, province or country a location part can mean, likeliest first, as
    (country, admin1) pairs: "CA" -> [("US", "CA"), ("CA", None)]."""
    letters = _NOT_LETTERS.sub("", text)
    return [(r.country, r.admin1) for r in _readings(text, bool(letters) and letters.isupper())]


@functools.cache
def _by_key(table_name):
    """key -> value of a name table, the first name with each key winning."""
    out = {}
    for name, value in {"ambiguous": AMBIGUOUS_CITIES, "clashes": NAME_CLASHES}[table_name].items():
        out.setdefault(key(name), value)
    return out


def _ambiguous_city(city):
    """The candidates of a bare city name several places share ("London"), or None."""
    return _by_key("ambiguous").get(key(city))


def _name_clash(text):
    """The NameClash for a name that is a state and a country ("Georgia"), or None."""
    return _by_key("clashes").get(key(text))


@functools.cache
def _and_names():
    """Normalised names that contain "and", which " and " / "&" must not split."""
    sources = [
        *(
            n
            for table in countries.SUBREGIONS.values()
            for s in table.SUBREGIONS
            for n in (s.name, *s.aliases)
        ),
        *(n for c in countries.COUNTRIES for n in (c.name, *c.aliases, *c.matched)),
        *(n for m in countries.METROS for n in (m.name, *m.aliases)),
        *(n for region in _regions.all_regions() for n in (region.name, *region.aliases)),
        *AND_NAMES,
    ]
    keys = (key(name.replace(",", " ")) for name in sources)
    return frozenset(k for k in keys if " and " in f" {k} ")
