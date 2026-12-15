"""The India pack's derived polygon layers, each a union of PIN area pieces (packbuild.india):
`states` and `districts` as the India Post directory files the PIN areas
(packbuild.ind.districts), plus the PIN pieces themselves.

A piece is a PIN area, or the part of one on either side of India's de facto boundary
(packbuild.ind.defacto); every row carries `india_view_only`. A unit with pieces on both sides
has two rows: `iso:IN-LA` (in India's de facto area) and `iso:IN-LA#india-view` (the rest), both
named alike; the engine shows the second only under the IN worldview.

Unions dissolve the pieces' shared edges exactly (regions_layer.union), unsimplified, so a
union answers exactly as its pieces do.
"""

from collections import defaultdict
from dataclasses import dataclass

from placewise.constants import naming as naming_const
from placewise.constants.countries.ind import subregions
from placewise.packs import IdTemplate

from ..layer import LayerData
from ..regions_layer import region_area_km2, union
from .names import other_names

SUFFIX = naming_const.IND_VIEW_ONLY_SUFFIX
PIN_ID_TEMPLATE = IdTemplate("pin:{pincode}")  # the india-view pieces keep their own ids


@dataclass(frozen=True)
class Piece:
    pin: int  # index of its PIN area
    rings: tuple  # (n, 2) (lon, lat) arrays, shells clockwise
    view_only: bool


def grouped(pieces, key_of):
    """{(key, view_only): [rings...]} for pieces whose PIN area has a key."""
    out = defaultdict(list)
    for p in pieces:
        key = key_of[p.pin]
        if key:
            out[key, p.view_only].extend(p.rings)
    return out


def union_rows(groups, fid):
    """[(key, view_only, Feature, km2)] for every group, ids fid(key) (+ SUFFIX for view-only
    pieces of a unit that also has pieces in India), smallest first within each key."""
    rows = []
    for (key, view_only), rings in sorted(groups.items()):
        both = (key, not view_only) in groups
        ident = fid(key) + (SUFFIX if view_only and both else "")
        feature = union(ident, rings)
        rows.append((key, view_only, ident, feature, region_area_km2(feature)))
    return rows


def polygon_layer(name, rows, columns, sources):
    """A LayerData from union_rows and {column: f(key) -> value} (all str unless noted)."""
    data = {"id": [r[2] for r in rows]}
    types = {"id": "str"}
    for col, (fn, kind) in columns.items():
        data[col] = [fn(r[0]) for r in rows]
        types[col] = kind
    data["india_view_only"] = [r[1] for r in rows]
    data["area_km2"] = [round(r[4], 2) for r in rows]
    types |= {"india_view_only": "bool", "area_km2": "f8"}
    return LayerData(name, "polygon", data, sources, features=[r[3] for r in rows], types=types)


def states_layer(pieces, state_of_pin, names, sources):
    """`state_of_pin[i]`: the PIN area's ISO 3166-2 code ("IN-KA"). Ids are the world pack's
    admin1 ids (`iso:IN-KA`); names, kinds and other names come from ISO 3166-2:IN as
    constants.countries.ind.subregions has it, with the curated names (datasets/names/ind.json)."""
    rows = union_rows(grouped(pieces, state_of_pin), lambda c: f"iso:{c}")

    def info(code):
        suffix = code.partition("-")[2]
        state, entry = subregions.BY_CODE[suffix], names.state(suffix)
        name = entry["name"] if entry else state.name
        return name, state.kind.replace("_", " "), [n for n in other_names(entry) if n != name]

    cols = {
        "name": (lambda c: info(c)[0], "str"),
        "iso": (lambda c: c, "str"),
        "kind": (lambda c: info(c)[1], "str"),
        "aliases": (lambda c: "|".join(info(c)[2]), "str"),
    }
    return polygon_layer("states", rows, cols, sources)


def districts_layer(pieces, district_of_pin, districts, sources):
    """`district_of_pin[i]`: the PIN area's district id; `districts` {id: districts.District}."""
    rows = union_rows(grouped(pieces, district_of_pin), lambda i: i)
    d = districts
    cols = {
        "name": (lambda i: d[i].name, "str"),
        "state_code": (lambda i: d[i].state_code, "str"),
        "indiapost_name": (lambda i: "|".join(d[i].indiapost_names), "str"),
        "aliases": (lambda i: "|".join(d[i].aliases), "str"),
    }
    return polygon_layer("districts", rows, cols, sources)


def pincodes_layer(pincodes, pieces, extra, sources):
    """The pincodes layer as pieces: a PIN area wholly in India keeps its feature and id; one
    reaching a neighbour's ground becomes its India part (`pin:<code>`) and the rest
    (`pin:<code>#india-view`, or `pin:<code>` when nothing is in India). Every row carries the
    PIN area's columns, `extra` ({column: per-PIN values, all str}) and `india_view_only`."""
    split = defaultdict(int)
    for p in pieces:
        split[p.pin] += 1
    cols = pincodes.columns
    data = {k: [] for k in (*cols, *extra, "india_view_only")}
    features = []
    for p in pieces:
        base = cols["id"][p.pin]
        ident = base + (SUFFIX if p.view_only and split[p.pin] > 1 else "")
        for k, values in (*cols.items(), *extra.items()):
            data[k].append(ident if k == "id" else values[p.pin])
        data["india_view_only"].append(p.view_only)
        whole = split[p.pin] == 1 and not p.view_only
        features.append(pincodes.features[p.pin] if whole else union(ident, p.rings))
    types = dict(pincodes.types) | {k: "str" for k in extra} | {"india_view_only": "bool"}
    return LayerData(
        "pincodes", "polygon", data, sources, features=features, types=types, id_template=PIN_ID_TEMPLATE
    )
