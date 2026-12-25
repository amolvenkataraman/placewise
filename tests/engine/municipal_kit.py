"""Synthetic municipal units and postcode areas over lookup_kit's invented world (open Pacific
water), marked by packbuild.municipal as the border packs are.

Alphaland (XA, lat 0..1, lon -140..-139), official `admin2` units of the pack `xaa`:
    Alpha City Ku  0.60..0.90, -139.60..-139.40   linked to Alpha City (geonames:1)
    Tinyville Cho  0.60..0.90, -139.40..-139.30   linked to Tinyville (geonames:2)
    Dock Ward      0.60..0.90, -139.70..-139.60   its own name, part of Alpha City
    Port Commune   0.50..0.55, -139.995..-139.90  no link; the land west of it is the coast
    Late Commune   0.54..0.58, -139.95..-139.85   overlaps Port Commune, after it in the layer
    Lake District  0.30..0.50, -139.90..-139.70   no municipality (but an admin 2 unit)
Gammaland (XC): Gamma Commune over the whole island's west half.
`world-towns` as towns_kit's, but Alpha City's outline crosses into Tinyville Cho (Takasago).
"""

from lookup_kit import CREATED, admin1_layer, airports_layer, box_feature, cities_layer, countries_layer
from towns_kit import TOWNS

from packbuild import municipal
from packbuild.admin2.packs import name_spec as admin_spec
from packbuild.names import LayerNames
from packbuild.names import build as build_names
from placewise.packs import LayerData, write_pack

VERSION = "2026.11"
UNITS = [
    # box, id, name, country, type
    ((0.60, -139.60, 0.90, -139.40), "xaa:1", "Alpha City Ku", "XA", "city"),
    ((0.60, -139.40, 0.90, -139.30), "xaa:2", "Tinyville Cho", "XA", "town"),
    ((0.60, -139.70, 0.90, -139.60), "xaa:3", "Dock Ward", "XA", "ward"),
    ((0.50, -139.995, 0.55, -139.90), "xaa:4", "Port Commune", "XA", "commune"),
    ((0.54, -139.95, 0.58, -139.85), "xaa:5", "Late Commune", "XA", "commune"),
    ((0.30, -139.90, 0.50, -139.70), "xaa:6", "Lake District", "XA", "district"),
    ((2.00, -140.00, 2.50, -139.80), "xcc:1", "Gamma Commune", "XC", "commune"),
]
MUNICIPAL = {"xaa:1", "xaa:2", "xaa:3", "xaa:4", "xaa:5", "xcc:1"}
GEONAMES = {"xaa:1": "geonames:1", "xaa:2": "geonames:2", "xcc:1": "geonames:404"}  # 404: no such city
CITY_GEONAMES = {"xaa:3": "geonames:1"}
STRETCHED = [((0.60, -139.60, 0.90, -139.30), *TOWNS[0][1:])]  # Alpha City's outline, over Tinyville Cho

# drawn towns: two in the south, and one an official unit covers
DRAWN = [
    ((0.10, -139.30, 0.30, -139.10), "drawn:XA:1", "Southby", "XA", "town"),
    ((0.10, -139.60, 0.30, -139.40), "drawn:XA:2", "Hand Drawn", "XA", "town"),
    ((0.60, -139.45, 0.90, -139.20), "drawn:XA:3", "Overdrawn", "XA", "town"),
]
DRAWN_GEONAMES = {"drawn:XA:1": "geonames:4"}
AREAS = [
    # box, id, code, country, place
    ((0.70, -139.55, 0.80, -139.45), "postal:XA:A100", "A100", "XA", "Alpha City"),
    ((0.10, -139.60, 0.30, -139.40), "postal:XA:A900", "A900", "XA", "Hand Drawn"),
]


def layer(name, rows, last="type", features=None):
    columns = {f: [r[1 + i] for r in rows] for i, f in enumerate(("id", "name", "country", last))}
    return LayerData(
        name,
        "polygon",
        columns,
        ("synthetic",),
        features=features or [box_feature(*r[0], r[1]) for r in rows],
    )


def official(rows=UNITS, name="admin2", **given):
    ids = {r[1] for r in rows}
    links = {
        "units": MUNICIPAL & ids,
        "geonames": {k: v for k, v in GEONAMES.items() if k in ids},
        "city_geonames": {k: v for k, v in CITY_GEONAMES.items() if k in ids},
    }
    return municipal.official(layer(name, rows), **(links | given))


def drawn(rows=DRAWN, accuracy=93.5, geonames=DRAWN_GEONAMES):
    return municipal.drawn(layer("municipalities", rows), accuracy=accuracy, geonames=geonames)


def areas(rows=AREAS, accuracy=88):
    return municipal.drawn(layer("postal_areas", rows, "place"), accuracy=accuracy)


def write(out, name, layers, covers=("XA",)):
    """A pack of `layers` with the name index the border packs have."""
    about = {"kind": "country", "covers": list(covers), "requires": ["world"]}
    specs = [
        admin_spec(x, x.name) if x.name in ("admin2", "admin3") else municipal.name_spec(x) for x in layers
    ]
    names = build_names(layers, specs)
    return write_pack(out, name, VERSION, layers, created=CREATED, about=about, names=names)


def write_named_world(out):
    """lookup_kit's world with its cities in a name index."""
    layers = [countries_layer(), admin1_layer(), cities_layer(), airports_layer()]
    names = build_names(layers, [LayerNames("cities", "locality")])
    return write_pack(out, "world", VERSION, layers, created=CREATED, names=names)
