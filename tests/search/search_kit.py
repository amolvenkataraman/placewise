"""A tiny synthetic world for the search tests: invented places in open Pacific water (the lookup
tests' Alphaland), with name indexes. Nothing real, nothing personal.

world pack        countries, admin1 (North/South Province, West Region ...), GeoNames-like cities
                  (Alpha City, two Rivertons, Seaview just offshore, Farout Reef far out at sea),
                  an airport (XAI / XAAA) serving Alpha City
alpha pack        towns (Alpha City and Riverton as outlines), metros (Alpha City metro area),
                  parks (Alpha Falls National Park, code ALFA), lakes (Lake Alpha)
world-parks pack  park_points: Alpha Falls National Park again, as a point
"""

import math

import numpy as np

from placewise.engine import Geocoder
from placewise.packs import LayerData, NameData, open_pack, write_pack
from tests.engine.lookup_kit import CREATED, admin1_layer, box_feature, countries_layer

ALPHA_CITY_BOX = (0.70, -139.62, 0.80, -139.40)
SOUTH_RIVERTON_BOX = (0.20, -139.30, 0.25, -139.25)
PARK_BOX = (0.30, -139.95, 0.40, -139.70)

CITIES = [
    # id, name, lat, lon, country, population, feature_code
    ("geonames:1", "Alpha City", 0.75, -139.5, "XA", 1_000_000, "PPLC"),
    ("geonames:2", "Tinyville", 0.75, -139.35, "XA", 1_000, "PPL"),
    ("geonames:3", "Beta Town", 0.25, -138.97, "XB", 500_000, "PPLA"),
    ("geonames:4", "Riverton", 0.22, -139.27, "XA", 30_000, "PPL"),
    ("geonames:5", "Riverton", 0.50, -138.70, "XB", 5_000, "PPL"),
    # a port whose point is just off Alphaland's west coast, and a reef far out at sea
    ("geonames:6", "Seaview", 0.75, -140.05, "XA", 20_000, "PPL"),
    ("geonames:7", "Farout Reef", 0.75, -140.6, "XA", 100, "PPL"),
]


def _rank(population):
    return 0.3 + 0.07 * math.log10(population + 1)


def world_layers():
    cities = LayerData(
        "cities",
        "point",
        {
            "id": [c[0] for c in CITIES],
            "name": [c[1] for c in CITIES],
            "country": [c[4] for c in CITIES],
            "admin1": [""] * len(CITIES),
            "feature_code": [c[6] for c in CITIES],
            "population": np.array([c[5] for c in CITIES], dtype=np.int64),
            "timezone": ["Pacific/Alpha"] * len(CITIES),
        },
        ("synthetic",),
        lat=np.array([c[2] for c in CITIES]),
        lon=np.array([c[3] for c in CITIES]),
    )
    airports = LayerData(
        "airports",
        "point",
        {
            "id": ["ourairports:XAAA"],
            "name": ["Alpha International Airport"],
            "iata": ["XAI"],
            "icao": ["XAAA"],
            "type": ["large_airport"],
            "municipality": ["Tinyville"],  # its own town, not the city it serves
            "country": ["XA"],
            "region": ["XA-N"],
        },
        ("synthetic",),
        lat=np.array([0.70]),
        lon=np.array([-139.70]),
    )
    return [countries_layer(), admin1_layer(), cities, airports]


def world_names(layers):
    countries, admin1 = layers[:2]
    rows = []
    for i, name in enumerate(countries.columns["name"]):
        rows.append((name, "countries", i, "country", 0.9, "official"))
        for col in ("iso2", "iso3", "id"):
            rows.append((countries.columns[col][i], "countries", i, "country", 0.9, "code"))
    for i, name in enumerate(admin1.columns["name"]):
        rows.append((name, "admin1", i, "admin1", 0.75, "official"))
        code = f"{admin1.columns['country'][i]}-{admin1.columns['code'][i]}"
        rows += [
            (code, "admin1", i, "admin1", 0.75, "code"),
            (admin1.columns["id"][i], "admin1", i, "admin1", 0.75, "code"),
        ]
    for i, c in enumerate(CITIES):
        rows += [
            (c[1], "cities", i, "locality", _rank(c[5]), "official"),
            (c[0], "cities", i, "locality", _rank(c[5]), "code"),
        ]
    rows += [
        ("Alpha International Airport", "airports", 0, "airport", 0.5, "official"),
        ("XAI", "airports", 0, "airport", 0.5, "code"),
        ("XAAA", "airports", 0, "airport", 0.5, "code"),
        ("ourairports:XAAA", "airports", 0, "airport", 0.5, "code"),
    ]
    return rows


def alpha_layers():
    towns = LayerData(
        "towns",
        "polygon",
        {"id": ["town:alpha-city", "town:riverton"], "name": ["Alpha City", "Riverton"]},
        ("synthetic",),
        features=[box_feature(*ALPHA_CITY_BOX), box_feature(*SOUTH_RIVERTON_BOX)],
    )
    metros = LayerData(
        "metros",
        "polygon",
        {"id": ["metro:alpha-city"], "name": ["Alpha City"]},
        ("synthetic",),
        features=[box_feature(0.60, -139.75, 0.95, -139.30)],
    )
    parks = LayerData(
        "reserves",
        "polygon",
        {
            "id": ["parks:ALFA"],
            "name": ["Alpha Falls National Park"],
            "aliases": ["Alpha Falls"],
            "code": ["ALFA"],
            "tier": np.array([1], dtype=np.int64),
        },
        ("synthetic",),
        features=[box_feature(*PARK_BOX)],
    )
    lakes = LayerData(
        "waters",
        "polygon",
        {"id": ["lake:alpha"], "name": ["Lake Alpha"]},
        ("synthetic",),
        features=[box_feature(0.45, -139.50, 0.50, -139.40)],
    )
    return [towns, metros, parks, lakes]


ALPHA_NAMES = [
    ("Alpha City", "towns", 0, "locality", _rank(1_000_000), "official"),
    ("town:alpha-city", "towns", 0, "locality", _rank(1_000_000), "code"),
    ("Riverton", "towns", 1, "locality", _rank(30_000), "official"),
    ("town:riverton", "towns", 1, "locality", _rank(30_000), "code"),
    ("Alpha City", "metros", 0, "region", 0.75, "official"),
    ("metro:alpha-city", "metros", 0, "region", 0.75, "code"),
    ("Alpha Falls National Park", "reserves", 0, "park", 0.8, "official"),
    ("Alpha Falls", "reserves", 0, "park", 0.8, "alias"),
    ("ALFA", "reserves", 0, "park", 0.8, "code"),
    ("parks:ALFA", "reserves", 0, "park", 0.8, "code"),
    ("Lake Alpha", "waters", 0, "water", 0.6, "official"),
    ("lake:alpha", "waters", 0, "water", 0.6, "code"),
]


def parks_layers():
    return [
        LayerData(
            "park_spots",
            "point",
            {"id": ["wikidata:Q900001"], "name": ["Alpha Falls National Park"], "radius_km": np.array([5.0])},
            ("synthetic",),
            lat=np.array([0.42]),  # 2.2 km north of the outline: Wikidata's park points are rough
            lon=np.array([-139.8]),
        )
    ]


PARKS_NAMES = [
    ("Alpha Falls National Park", "park_spots", 0, "park", 0.7, "official"),
    ("wikidata:Q900001", "park_spots", 0, "park", 0.7, "code"),
    ("Q900001", "park_spots", 0, "park", 0.7, "code"),
]


def write_packs(out_dir):
    """The three packs, opened, each with a name index."""
    built = []
    for name, layers, rows in (
        ("world", world_layers(), None),
        ("alpha", alpha_layers(), ALPHA_NAMES),
        ("parkspots", parks_layers(), PARKS_NAMES),
    ):
        rows = rows if rows is not None else world_names(layers)
        path = write_pack(out_dir, name, "2026.11", layers, created=CREATED, names=NameData.from_rows(rows))
        built.append(open_pack(path))
    return built


def geocoder(out_dir, overrides=None):
    return Geocoder(packs=write_packs(out_dir), overrides=overrides)


# ids the alpha pack retired (docs/pack-format.md, "Retired ids"), as packbuild.ind.retired writes
# them: one to Alpha City, one through it, one with no successor, and one a pack still has
RETIRED = {
    "format": 1, "pack": "alpha", "since": "2026.10", "release": "2026.11", "until": "2027.11",
    "entries": [
        {"id": "geonames:2", "to": "geonames:1", "rule": "name-state", "note": "still in the world pack"},
        {"id": "old:alpha-city", "to": "geonames:1", "rule": "name-state", "note": "0.1 km"},
        {"id": "old:gone", "to": None, "rule": "name-state", "note": "ambiguous: two of its name"},
        {"id": "old:older", "to": "old:alpha-city", "rule": "name-state", "note": "renamed twice"},
    ],
}  # fmt: skip


def write_retired(src_dir, out_path):
    """The alpha pack written by write_packs into `src_dir`, as a `.pw` carrying RETIRED."""
    from packbuild.pack3.convert import convert

    convert(f"{src_dir}/alpha-2026.11", out_path, retired=RETIRED)
    return out_path


__all__ = [
    "ALPHA_CITY_BOX",
    "PARK_BOX",
    "RETIRED",
    "SOUTH_RIVERTON_BOX",
    "geocoder",
    "write_packs",
    "write_retired",
]
