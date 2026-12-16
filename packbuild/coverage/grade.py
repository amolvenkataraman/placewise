"""The data-quality grade of a country, for placewise-data's README map (coverage/map.svg).

One ordinal grade per country, derived only from a coverage report's de facto population shares
(packbuild.coverage.report):

- the **level** is the deepest admin level L (0 to 3) such that the packs answer `admin<n>:*` for
  at least THRESHOLD of the country's people at every level n from 1 to L; 0 ("country only")
  when not even admin 1 reaches it;
- **local names** is set when `admin<L>:local` (the graded level named in a language of the
  place's local-use list) reaches THRESHOLD too.

A country the report has no number for (no cell centre falls in it, so its shares are null, or the
report does not list it: Natural Earth's small units the world pack folds into others) is "not
measured". Stdlib only: placewise-data's CI imports it.
"""

from dataclasses import dataclass

THRESHOLD = 0.9  # of the country's people
LEVELS = (0, 1, 2, 3)
LABELS = {
    None: "not measured",
    0: "country only",
    1: "admin 1 (states, provinces)",
    2: "admin 2 (counties, districts)",
    3: "admin 3 (municipalities)",
}


@dataclass(frozen=True)
class Grade:
    level: int | None  # None: not measured
    local: bool = False

    @property
    def label(self):
        return LABELS[self.level]


def key(level, language="*"):
    return f"admin{level}:{language}"


def grade(population_share):
    """The Grade of one country from its `population_share` ({key: share or None}, or None)."""
    if not population_share or population_share.get(key(0)) is None:
        return Grade(None)
    level = 0
    for n in LEVELS[1:]:
        share = population_share.get(key(n))
        if share is None or share < THRESHOLD:
            break
        level = n
    local = (population_share.get(key(level, "local")) or 0.0) >= THRESHOLD
    return Grade(level, local)


def grades(doc):
    """{country code: Grade} over a coverage report's de facto countries ("-", the cells no
    country claims, left out)."""
    countries = doc["worldviews"]["de_facto"]["countries"]
    return {c: grade((v or {}).get("population_share")) for c, v in countries.items() if c != "-"}
