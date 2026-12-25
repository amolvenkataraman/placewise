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
| `city_geonames` | the id of the bigger city people name instead (a ward of Tokyo: Tokyo); usually "" |
| `accuracy` | how often the drawn outlines were right where they were measured, percent; "" unknown |

Every layer also needs `id`, `name` and `country` (ISO 3166-1 alpha-2, the country the ground is in de
facto), and takes `type`, `source` and `name_<tag>` as an `admin2` layer does (packbuild.admin2.packs).

Link `geonames` only where the row is that town: the answer is then the row's place, with its id, point,
population and names. An id the world pack doesn't have counts as none. Leave it "" when unsure: the
unit then answers with its own name.
"""

import dataclasses
import re

from placewise.constants import naming, postal

from .names import LayerNames, Rank

GEONAMES_ID = re.compile(r"geonames:[1-9][0-9]*")
LEVELS = (naming.ADMIN2_LAYER, naming.ADMIN3_LAYER, naming.ADMIN4_LAYER)
DRAWN = (naming.MUNICIPALITIES_LAYER, postal.AREAS_LAYER)
RANK = Rank(base=0.45)  # as packbuild.admin2.packs: a unit without its population


def official(layer, units=None, geonames=None, city_geonames=None):
    """`layer` (an admin2, admin3 or admin4 LayerData) with its municipalities marked: `units` their
    ids (None: every row); `geonames` and `city_geonames` {unit id: "geonames:<n>"}."""
    if layer.name not in LEVELS:
        raise ValueError(f"{layer.name}: municipal units are rows of {', '.join(LEVELS)}")
    ids = _ids(layer)
    units = set(ids) if units is None else _known("units", units, ids)
    columns = {naming.MUNICIPAL_FIELD: ["1" if i in units else "" for i in ids]}
    columns |= _links(ids, units, geonames, city_geonames)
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
