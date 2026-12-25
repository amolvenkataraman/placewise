"""Synthetic official states (a `states` layer with a `country` column) over lookup_kit's and
worldview_kit's invented worlds.

lookup_kit's Alphaland (XA): the world pack's line between North and South Province is lat 0.5; the
official one is 0.55, and East Province (lon -139.3..-139) is new: the world pack doesn't have it.
    North   iso:XA-N  0.55..1.00, -139.995..-139.30  (the land west of it is the coast)
    South   iso:XA-S  0.00..0.55, -140.00..-139.30
    East    iso:XA-E  0.00..1.00, -139.30..-138.95   (its file draws 5 km into Betaland)
Betaland (XB): a unit drawn from other data (`method` derived) and one with another country's id.
"""

from lookup_kit import CREATED, admin1_layer, airports_layer, box_feature, cities_layer, countries_layer

from packbuild.names import LayerNames
from packbuild.names import build as build_names
from packbuild.state_borders.build import name_spec
from placewise.packs import LayerData, write_pack

SOURCE = "xaa-states/states:polygon"
UNITS = [
    # box, id, name, country, code, type, method
    ((0.55, -139.995, 1.00, -139.30), "iso:XA-N", "Province du Nord", "XA", "N", "Province", ""),
    ((0.00, -140.00, 0.55, -139.30), "iso:XA-S", "Province du Sud", "XA", "S", "Province", ""),
    ((0.00, -139.30, 1.00, -138.95), "iso:XA-E", "East Province", "XA", "E", "Province", ""),
]
# North Province no longer exists: the Midlands took its ground, but for the strip its file leaves out
SINCE = [
    ((0.50, -139.90, 0.97, -139.30), "iso:XA-M", "Midlands", "XA", "M", "Province", ""),
    ((0.00, -139.90, 0.50, -139.30), "iso:XA-S", "Province du Sud", "XA", "S", "Province", ""),
]
UNUSABLE = [
    ((0.0, -139.0, 1.0, -138.5), "iso:XB-Q", "Drawn Region", "XB", "Q", "Region", "derived"),
    ((0.0, -139.0, 1.0, -138.5), "iso:XA-S", "Stray Province", "XB", "S", "Region", ""),
]
# over worldview_kit's world: each reaches into its neighbours
WORLDVIEW_UNITS = [
    ((10.4, -150.0, 11.5, -148.9), "iso:XA-N", "North", "XA", "N", "Province", ""),
    ((10.0, -150.0, 10.4, -148.9), "iso:XA-S", "South", "XA", "S", "Province", ""),
    ((10.0, -149.0, 11.0, -148.6), "iso:XB-NEW", "New Region", "XB", "NEW", "Region", ""),
    ((10.0, -148.0, 10.7, -147.0), "iso:XD-01", "Delta South", "XD", "01", "Region", ""),
    ((10.7, -148.0, 11.0, -147.0), "iso:XD-02", "Delta North", "XD", "02", "Region", ""),
    ((12.0, -150.0, 12.5, -149.5), "iso:XC-NEW", "New Gamma", "XC", "NEW", "Region", ""),
]


def layer(rows, **more):
    more.setdefault("in_world", ["1" if r[1] in ("iso:XA-N", "iso:XA-S") else "" for r in rows])
    columns = {f: [r[1 + i] for r in rows] for i, f in enumerate(("id", "name", "country", "code", "type"))}
    if any(r[6] for r in rows):
        columns["method"] = [r[6] for r in rows]
    features = [box_feature(*r[0], r[1]) for r in rows]
    return LayerData("states", "polygon", columns | more, ("synthetic",), features=features)


def write(out, name, rows, covers, **more):
    about = {"kind": "country", "covers": list(covers), "requires": ["world"]}
    data = layer(rows, **more)
    names = build_names([data], [name_spec(data)])
    return write_pack(out, name, "2026.11", [data], created=CREATED, about=about, names=names)


def write_named_world(out):
    """lookup_kit's world with its admin1s and cities in a name index."""
    layers = [countries_layer(), admin1_layer(), cities_layer(), airports_layer()]
    names = build_names(layers, [LayerNames("admin1", "admin1"), LayerNames("cities", "locality")])
    return write_pack(out, "world", "2026.11", layers, created=CREATED, names=names)
