"""The columns that let a layer name the town of a point (crates/placewise-engine naming/municipal.rs,
postal_areas.rs; docs/naming.md, "Municipal units"), set on a finished LayerData.

A country's official municipalities, on the `admin2` or `admin3` layer that already holds them (or an
`admin4` one, for a level no Result field shows):

    layer = municipal.official(layer, units={"jpn:28216", ...}, geonames={"jpn:28216": "geonames:1851012"})

The towns drawn where no official borders exist, and postcode areas drawn the same way:

    towns = municipal.drawn(LayerData("municipalities", "polygon", ...), accuracy=93.5, geonames=...)
    codes = municipal.drawn(LayerData("postal_areas", "polygon", ...), accuracy=88)

| Column | |
|---|---|
| `municipal` | "1" for a unit that is the municipality its people call their town, else "" |
| `method` | "derived" for an outline drawn from other data; no column where every outline is official |
| `geonames` | the world pack's `cities` id that is the town ("geonames:<n>"); "" when none is |
| `city_geonames` | the id of the bigger city the unit is part of (a ward of Tokyo: Tokyo); usually "" |
| `city_unit` | that city as the id of another unit of any pack, where no world city is it (Badung) |
| `own_towns` | the ids of the world cities inside the unit that govern themselves, "|" between them |
| `town_names` | the tags of its `name_<tag>` names that are its town's official names ("tr"); "1": all |
| `accuracy` | how often the drawn outlines were right where they were measured, percent; "" unknown |

Every layer also needs `id`, `name` and `country` (ISO 3166-1 alpha-2, the country the ground is in de
facto), and takes `type`, `source` and `name_<tag>` as an `admin2` layer does (packbuild.admin2.packs).

Link `geonames` only where the row is that town: the answer is then the row's place, with its id, point,
population and names. An id the world pack doesn't have counts as none. Leave it "" when unsure: the
unit then answers with its own name.

Give `city_geonames` or `city_unit` only to a unit that really is part of that city: a ward, a borough,
an urban district. A town near a bigger city is not: the lookup would call it by that city.

`own_towns` is for a town with its own government and no outline in the pack, inside a unit of another
name: Pattaya in Bang Lamung district. Where the lookup's city score names it, it answers instead of the
unit, as it did without the pack. Leave out a town that is only big or well known: it is the lookup's
sublocality within 2 km of its point.

`town_names` lets a linked town take the unit's names ("Buca") before the world pack's ("Buca district")
in the languages the unit has; the world pack keeps the id and the other languages, and curated names win.
Leave a unit out where its names are the district's and not the town's ("Mueang Chiang Mai", "Buk-gu,
Pohang-si"), and a language where the name is a romanisation no better than the world pack's. The
engine leaves out only one that is the town's name without its accents ("Nevsehir").
"""

import dataclasses
import re
from collections import Counter

from placewise.constants import naming, postal

from .names import LayerNames, Rank

GEONAMES_ID = re.compile(r"geonames:[1-9][0-9]*")
LEVELS = (naming.ADMIN2_LAYER, naming.ADMIN3_LAYER, naming.ADMIN4_LAYER)
DRAWN = (naming.MUNICIPALITIES_LAYER, postal.AREAS_LAYER)
RANK = Rank(base=0.45)  # as packbuild.admin2.packs: a unit without its population


def official(
    layer, units=None, geonames=None, city_geonames=None, city_unit=None, own_towns=None, town_names=()
):
    """`layer` (an admin2, admin3 or admin4 LayerData) with its municipalities marked: `units` their
    ids (None: every row); `geonames` and `city_geonames` {unit id: "geonames:<n>"}; `city_unit` {unit
    id: another unit's id}; `own_towns` {unit id: ("geonames:<n>", ...)}; `town_names` the ids of the
    linked units whose names are their town's, or {unit id: the tags of those that are}."""
    if layer.name not in LEVELS:
        raise ValueError(f"{layer.name}: municipal units are rows of {', '.join(LEVELS)}")
    ids = _ids(layer)
    units = set(ids) if units is None else _known("units", units, ids)
    columns = {naming.MUNICIPAL_FIELD: ["1" if i in units else "" for i in ids]}
    links = _links(ids, units, geonames, city_geonames)
    columns |= links | _city_units(ids, units, city_unit, links) | _own_towns(ids, units, own_towns)
    if town_names:
        columns[naming.TOWN_NAMES_FIELD] = _town_names(layer, ids, town_names, links)
    return _with(layer, columns)


def drawn(layer, accuracy=None, geonames=None, city_geonames=None):
    """`layer` (a `municipalities` or `postal_areas` LayerData, or an admin level drawn from other data
    whose every row is a municipality) marked as derived; `accuracy` a measured percent for every
    row, or {unit id: percent}."""
    if layer.name not in (*LEVELS, *DRAWN):
        raise ValueError(f"{layer.name}: drawn units are rows of {', '.join((*LEVELS, *DRAWN))}")
    ids = _ids(layer)
    columns = {naming.METHOD_FIELD: [naming.METHOD_DERIVED] * len(ids)}
    if layer.name in LEVELS:
        columns[naming.MUNICIPAL_FIELD] = ["1"] * len(ids)
    if accuracy is not None:
        by_id = accuracy if isinstance(accuracy, dict) else dict.fromkeys(ids, accuracy)
        _known("accuracy", by_id, ids)
        columns[naming.ACCURACY_FIELD] = [_percent(by_id[i]) if i in by_id else "" for i in ids]
    if layer.name == postal.AREAS_LAYER:
        if geonames or city_geonames:
            raise ValueError("a postcode area is no town: it has no geonames or city_geonames")
    else:
        columns |= _links(ids, set(ids), geonames, city_geonames)
    return _with(layer, columns)


def name_spec(layer):
    """The name index of an `admin4`, `municipalities` or `postal_areas` layer: `name`, and each
    `name_<tag>` as another name. A town linked to a world city is left out, as that city is already
    found by its names and a lookup answers it; get() finds every row by id, indexed or not. Leave a
    `postal_areas` layer out of the index where the world-postal pack has the country's codes."""
    kinds = {naming.ADMIN4_LAYER: "locality", naming.MUNICIPALITIES_LAYER: "locality"}
    kind = {**kinds, postal.AREAS_LAYER: "postal_code"}[layer.name]
    others = tuple(f for f in layer.columns if f.startswith("name_"))
    skip = naming.GEONAMES_FIELD if naming.GEONAMES_FIELD in layer.columns else None
    return LayerNames(layer.name, kind, aliases=others, rank=RANK, skip=skip)


def _ids(layer):
    if layer.kind != "polygon" or "country" not in layer.columns:
        raise ValueError(f"{layer.name}: needs outlines and a `country` column")
    ids = list(layer.columns["id"])
    if len(set(ids)) != len(ids):
        raise ValueError(f"{layer.name}: ids repeat")
    return ids


def _known(what, given, ids):
    given = set(given)
    if missing := sorted(given - set(ids)):
        raise ValueError(f"{what}: not in the layer: {', '.join(missing[:5])}")
    return given


def _links(ids, units, geonames, city_geonames):
    """The two link columns ({} for one with no links: a missing column reads as empty)."""
    out = {}
    for field, links in ((naming.GEONAMES_FIELD, geonames), (naming.CITY_GEONAMES_FIELD, city_geonames)):
        links = {k: v for k, v in (links or {}).items() if v}
        if not links:
            continue
        _known(field, links, ids)
        if odd := sorted(k for k in links if k not in units):
            raise ValueError(f"{field}: not municipal units: {', '.join(odd[:5])}")
        if bad := sorted(v for v in links.values() if not GEONAMES_ID.fullmatch(v)):
            raise ValueError(f"{field}: not a world cities id (geonames:<n>): {', '.join(bad[:5])}")
        out[field] = [links.get(i, "") for i in ids]
    return out


def _city_units(ids, units, city_unit, links):
    given = {k: v for k, v in (city_unit or {}).items() if v}
    if not given:
        return {}
    field = naming.CITY_UNIT_FIELD
    _known(field, given, ids)
    if odd := sorted(k for k in given if k not in units):
        raise ValueError(f"{field}: not municipal units: {', '.join(odd[:5])}")
    if itself := sorted(k for k, v in given.items() if k == v):
        raise ValueError(f"{field}: a unit is not part of itself: {', '.join(itself[:5])}")
    if world := sorted(v for v in given.values() if v.startswith("geonames:")):
        raise ValueError(f"{field}: world cities go in city_geonames: {', '.join(world[:5])}")
    cities = dict(zip(ids, links.get(naming.CITY_GEONAMES_FIELD, ()), strict=False))
    if both := sorted(k for k in given if cities.get(k)):
        raise ValueError(f"{field}: has city_geonames too: {', '.join(both[:5])}")
    return {field: [given.get(i, "") for i in ids]}


def _own_towns(ids, units, own_towns):
    given = {k: tuple(v) for k, v in (own_towns or {}).items() if v}
    if not given:
        return {}
    field = naming.OWN_TOWNS_FIELD
    _known(field, given, ids)
    if odd := sorted(k for k in given if k not in units):
        raise ValueError(f"{field}: not municipal units: {', '.join(odd[:5])}")
    if bad := sorted(v for towns in given.values() for v in towns if not GEONAMES_ID.fullmatch(v)):
        raise ValueError(f"{field}: not a world cities id (geonames:<n>): {', '.join(bad[:5])}")
    return {field: [naming.LIST_SEPARATOR.join(given.get(i, ())) for i in ids]}


def _town_names(layer, ids, given, links):
    """The `town_names` column: each unit alone linked to its town, and not a ward of it."""
    field = naming.TOWN_NAMES_FIELD
    _known(field, given, ids)
    tags = {c.removeprefix("name_").replace("_", "-") for c in layer.columns if c.startswith("name_")}
    if not tags:
        raise ValueError(f"{field}: {layer.name} has no name_<tag> column, so no name says its language")
    given = given if isinstance(given, dict) else dict.fromkeys(given, ("1",))
    if odd := sorted({t for of in given.values() for t in of} - tags - {"1"}):
        raise ValueError(f"{field}: no name_<tag> column for {', '.join(odd[:5])}")
    towns = links.get(naming.GEONAMES_FIELD) or [""] * len(ids)
    cities = links.get(naming.CITY_GEONAMES_FIELD) or [""] * len(ids)
    count = Counter(towns)
    pairs = zip(ids, towns, cities, strict=True)
    if odd := [i for i, town, city in pairs if i in given and (count[town] > 1 or town in ("", city))]:
        raise ValueError(f"{field}: not the one unit that is its town: {', '.join(odd[:5])}")
    return [naming.LIST_SEPARATOR.join(given.get(i, ())) for i in ids]


def _percent(value):
    value = float(value)
    if not 0 <= value <= 100:
        raise ValueError(f"accuracy is a percent, 0 to 100, not {value}")
    return f"{value:.1f}".removesuffix(".0")


def _with(layer, columns):
    """`layer` with text `columns` set."""
    if layer.types:
        types = {**layer.types, **dict.fromkeys(columns, "str")}
        return dataclasses.replace(layer, columns={**layer.columns, **columns}, types=types)
    return dataclasses.replace(layer, columns={**layer.columns, **columns})
