"""Reading a search query: the name, the context after a comma ("Springfield, IL", "Paris,
France", "Union Station, Toronto"), codes, placewise ids, coordinates typed as text, and the other
names location search knows for it (city aliases such as Bangalore, metros such as GTA)."""

import re
from dataclasses import dataclass

from .host import TEXT

_QID = re.compile(r"[Qq]\d+")


@dataclass(frozen=True, slots=True)
class Query:
    """A query read for search. `context` lists the (country alpha-2, admin1 code or None)
    readings of the text after the comma, likeliest first; `context_place` is that text when it
    names no country or region (a city: "Union Station, Toronto"). `aliases` are (key, (country,
    admin1)) of other names of the city (Bombay -> mumbai); `region_ids` the ids of curated
    regions the name means (GTA -> region:gta); `fallback_keys` the name without generic words
    ("Peel Region" -> peel); `water_keys` the name without a water word, looked up among waters
    ("Mississippi River" -> mississippi); `trailing` the query read with its last word as context
    ("Paris TX"). A postcode with a space ("SW1A 1AA") has `code` without it and `code_head`, its
    first part, to try when the whole code matches nothing (the district SW1A)."""

    raw: str
    name: str
    key: str
    context: tuple[tuple[str, str | None], ...] = ()
    context_place: str | None = None
    point: tuple[float, float] | None = None
    id: str | None = None
    code_like: bool = False  # the whole text could be a code
    aliases: tuple[tuple[str, tuple[str, str | None]], ...] = ()
    region_ids: tuple[str, ...] = ()
    fallback_keys: tuple[str, ...] = ()
    water_keys: tuple[str, ...] = ()
    trailing: "Query | None" = None
    code: str | None = None  # the text matched against codes ("YYZ" in "YYZ airport")
    code_head: str | None = None  # a spaced postcode's first part ("SW1A" in "SW1A 1AA")
    airport: bool = False  # the text says "airport": an airport code means the airport

    @property
    def is_id(self):
        return self.id is not None and not _QID.fullmatch(self.raw.strip())


def parse_query(text):
    """The Query for `text`; ValueError when it is empty. Read by the compiled search
    (crates/placewise-search, query.rs) over placewise.text's tables."""
    from placewise import _core

    return _query(_core.read_query(str(text), TEXT))


def _query(d):
    trailing = d["trailing"]
    return Query(
        raw=d["raw"],
        name=d["name"],
        key=d["key"],
        context=tuple(tuple(r) for r in d["context"]),
        context_place=d["context_place"],
        point=tuple(d["point"]) if d["point"] is not None else None,
        id=d["id"],
        code_like=d["code_like"],
        aliases=tuple((k, tuple(r)) for k, r in d["aliases"]),
        region_ids=tuple(d["region_ids"]),
        fallback_keys=tuple(d["fallback_keys"]),
        water_keys=tuple(d["water_keys"]),
        trailing=_query(trailing) if trailing is not None else None,
        code=d["code"],
        code_head=d["code_head"],
        airport=d["airport"],
    )
