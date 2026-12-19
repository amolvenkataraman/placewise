"""Pure naming rules on plain values: no packs, no arrays (docs/naming.md)."""

import re
import unicodedata

from placewise import _core
from placewise.constants import naming as const


def rolls_up(population, head_population):
    """Whether a locality's city is its metro's head city rather than itself: it has fewer than
    CITY_KEEP_POPULATION people and the head has CITY_ROLL_UP_RATIO times as many. Unknown
    populations never roll up."""
    if population is None or head_population is None or population < 0 or head_population < 0:
        return False
    return (
        population < const.CITY_KEEP_POPULATION and head_population >= const.CITY_ROLL_UP_RATIO * population
    )


_BRACKETS = re.compile(r"\([^()]*\)")


def office_area_name(name):
    """A post office's name without its type ("Whitefield S.O" -> "Whitefield"): bracketed words
    dropped (a district, "Old Town S.O (Khorda)", or the office it reports to, "Mahua (Ambah So)B.O"),
    then the words before the first type (const.OFFICE_SUFFIXES, dots ignored: "S. O.", "SO.",
    "Sub Post Office") after the first word, which may be followed by the town it reports to
    ("Gandhi Bazar SO Amritsar"). Nothing left: the name. docs/naming.md, "India Post office names"."""
    words = _BRACKETS.sub(" ", name).split()
    keys = [w.upper().replace(".", "") for w in words]
    types = [t.upper().replace(".", "").split() for t in const.OFFICE_SUFFIXES]
    cut = next((i for i in range(1, len(words)) if any(keys[i : i + len(t)] == t for t in types)), len(words))
    area = " ".join(words[:cut]).strip()
    return area or name.strip()


def fold(name):
    """A name for comparison: case and accents ignored."""
    if name and name.isascii():  # nothing to decompose
        return name.casefold().strip()
    decomposed = unicodedata.normalize("NFKD", name or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold().strip()


def extends(name, base):
    """Whether `name` is `base` with words added ("East Los Angeles" extends "Los Angeles"; "Los
    Angeles" doesn't extend itself, "Losa" doesn't extend "Los")."""
    words, inner = fold(name).split(), fold(base).split()
    n = len(inner)
    return 0 < n < len(words) and any(words[i : i + n] == inner for i in range(len(words) - n + 1))


def generic_park_name(name):
    """Whether a park name only says what kind of land it is ("Open Space", "Unknown Park"):
    placewise.constants.parks.GENERIC_NAMES, as the engine reads them."""
    return _core.generic_park_name(name)
