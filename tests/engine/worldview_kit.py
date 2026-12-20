"""A tiny synthetic world with disputed areas, for the worldview tests: invented places in open
Pacific water, nothing real. What each view answers is a synthetic worldview dataset (DATASET, in
placewise-data's `datasets/worldviews` shape), compiled into the pack's worldview tables
(packbuild.worldviews.tables): the world pack is written as schema 2, then converted to a `.pw`
carrying them.

            Nowhere Glacier (unit NWG, nobody's: answered as its holder XA)   lat 11 - 11.5
Alphaland (XA)            | Betaland (XB)               | Deltaland (XD)
North Province            |   North Strip (area: XA     |   Delta North (admin-1 XB claims:
                          |   claims it, XB holds it)   |   flagged, XB's view takes it)
South Province            | East Region                 |   Delta South
  Quiet Strip (area: XB claims it, XA holds it)         |   Odd Bit (area, not flagged)
lon -150 .. -149          | -149 .. -148                | -148 .. -147         lat 10 - 11

Gammaland (XC, island, lat 12 - 12.5, lon -150 .. -149.5): its own country; the XA view merges it
into XA as the view-only admin-1 "Gamma Region", its own admin-1 demoted to the admin-2. Drowned
Rock, 11 km north of it, is an area outside every country polygon that has no holder (Natural
Earth draws it in Gammaland; the XA view gives it to XC). Epsilonland (XE, lat 13 - 13.2) has one
admin-1, unnamed. Far Reef (lat 13.65 - 13.7), 50 km from any coast, is held by XD.
Deltaland's view claims all of Betaland (a whole-country claim, not flagged).
"""

import numpy as np
from lookup_kit import box_feature

from packbuild.pack3.convert import convert
from packbuild.worldviews.tables import compile_tables
from placewise.packs import LayerData, write_pack

CREATED = "2026-11-17T00:00:00Z"
VIEWS = ("xa", "xb", "xd")

DATASET = {
    "areas": {
        "areas": {
            "ne:1": {
                "holder": "XB", "claimants": ["XB", "XA", "XD"], "decision": "0101",
                "views": {
                    "XA": {"country": "XA", "admin1": "iso:XA-N"},
                    "XD": {"country": "XD", "admin1": None},
                },
            },
            "ne:2": {
                "holder": "XA", "claimants": ["XA", "XB"], "decision": "0102",
                "views": {"XB": {"country": "XB"}},
            },
            "ne:3": {
                "holder": "XA", "admin1": "iso:XA-N", "claimants": ["XA", "XB"], "decision": "0103",
                "views": {"XB": {"country": "XB", "admin1": None}},
            },
            "ne:4": {"holder": "XD", "disputed": False, "claimants": ["XD"], "decision": "0104", "views": {}},
            "ne:5": {
                "holder": None, "ne_holder": "CCC", "admin1": None, "claimants": ["XC", "XA"],
                "decision": "0108", "views": {"XA": {"country": "XC", "admin1": None, "ne": "CCC"}},
            },
            "ne:6": {"holder": "XD", "claimants": ["XD", "XB"], "decision": "0109", "views": {}},
        }
    },
    "units": {
        "units": {
            "ne:NWG": {
                "holder": "XA", "admin1": "iso:XA-N", "decision": "0103",
                "views": {"XB": {"country": "XB", "admin1": None}},
            },
            "iso:XC": {
                "holder": "XC", "decision": "0105",
                "views": {"XA": {"country": "XA", "admin1": "iso:XA-C", "demote": True}},
            },
            "iso:XB": {
                "holder": "XB", "disputed": False, "decision": "0106",
                "views": {"XD": {"country": "XD", "admin1": None}},
            },
        }
    },
    "subdivisions": {
        "subdivisions": {
            "iso:XD-02": {
                "holder": "XD", "disputed": True, "claimants": ["XD", "XB"], "decision": "0107",
                "views": {"XB": {"country": "XB", "admin1": None}},
            }
        },
        "view_only": {"iso:XA-C": {"name": "Gamma Region", "country": "XA", "decision": "0105"}},
    },
    "names": {
        "names": {"ne:1": {"default": "North Strip", "views": {"XA": "Alpha North"}, "decision": "0101"}}
    },
}  # fmt: skip

COUNTRIES = [
    # id, name, iso2, iso3, adm0_a3, sovereign, box, {view: adm0_a3}
    ("iso:XA", "Alphaland", "XA", "XAA", "AAA", "Alphaland", (10, -150, 11, -149), {}),
    ("iso:XB", "Betaland", "XB", "XBB", "BBB", "Betaland", (10, -149, 11, -148), {"xd": "DDD"}),
    ("iso:XD", "Deltaland", "XD", "XDD", "DDD", "Deltaland", (10, -148, 11, -147), {}),
    ("ne:NWG", "Nowhere Glacier", "", "", "NWG", "Nowhere", (11, -150, 11.5, -149.5),
     {"xa": "AAA", "xb": "BBB"}),
    ("iso:XC", "Gammaland", "XC", "XCC", "CCC", "Alphaland", (12, -150, 12.5, -149.5), {}),
    ("iso:XE", "Epsilonland", "XE", "XEE", "EEE", "Epsilonland", (13, -150, 13.2, -149.8), {}),
]  # fmt: skip

ADMIN1 = [
    # id, name, country, adm0_a3, box
    ("iso:XA-N", "North Province", "XA", "AAA", (10.5, -150, 11, -149)),
    ("iso:XA-S", "South Province", "XA", "AAA", (10, -150, 10.5, -149)),
    ("iso:XB-E", "East Region", "XB", "BBB", (10, -149, 11, -148)),
    ("iso:XD-01", "Delta South", "XD", "DDD", (10, -148, 10.5, -147)),
    ("iso:XD-02", "Delta North", "XD", "DDD", (10.5, -148, 11, -147)),
    ("ne:NWG+00?", "Glacier", "", "NWG", (11, -150, 11.5, -149.5)),
    ("iso:XC-01", "Gamma Island", "XC", "CCC", (12, -150, 12.5, -149.5)),
    ("ne:EEE+99?", "", "XE", "EEE", (13, -150, 13.2, -149.8)),
]

AREAS = [
    # id, name, holder adm0_a3, box, {view: adm0_a3}
    ("ne:1", "North Strip", "BBB", (10.8, -149, 11, -148), {"xa": "AAA", "xb": "BBB", "xd": "DDD"}),
    ("ne:2", "Quiet Strip", "AAA", (10, -149.3, 10.2, -149), {"xa": "AAA", "xb": "BBB", "xd": "AAA"}),
    ("ne:3", "Nowhere Glacier", "NWG", (11, -150, 11.5, -149.5), {"xa": "AAA", "xb": "BBB", "xd": "-99"}),
    ("ne:4", "Odd Bit", "DDD", (10, -147.2, 10.2, -147), {"xa": "B99", "xb": "DDD", "xd": "DDD"}),
    ("ne:5", "Drowned Rock", "CCC", (12.6, -149.8, 12.65, -149.75), {"xa": "CCC", "xb": "CCC", "xd": "CCC"}),
    ("ne:6", "Far Reef", "DDD", (13.65, -149.3, 13.7, -149.25), {"xa": "DDD", "xb": "DDD", "xd": "DDD"}),
]

CITIES = [
    # id, name, lat, lon, country
    ("geonames:1", "Alpha City", 10.75, -149.5, "XA"),
    ("geonames:2", "Beta Town", 10.4, -148.5, "XB"),
    ("geonames:3", "Strip Town", 10.9, -148.5, "XB"),
    ("geonames:4", "Delta Town", 10.5, -147.5, "XD"),
    ("geonames:5", "Gamma Port", 12.25, -149.75, "XC"),
]


def _countries():
    columns = {
        "id": [c[0] for c in COUNTRIES],
        "name": [c[1] for c in COUNTRIES],
        "iso2": [c[2] for c in COUNTRIES],
        "iso3": [c[3] for c in COUNTRIES],
        "adm0_a3": [c[4] for c in COUNTRIES],
        "sovereign": [c[5] for c in COUNTRIES],
    }
    for view in VIEWS:
        columns[f"adm0_a3_{view}"] = [c[7].get(view, c[4]) for c in COUNTRIES]
    features = [box_feature(*c[6], fid=c[0]) for c in COUNTRIES]
    types = {name: "str" for name in columns}
    return LayerData("countries", "polygon", columns, ("synthetic",), features=features, types=types)


def _admin1():
    columns = {
        "id": [a[0] for a in ADMIN1],
        "name": [a[1] for a in ADMIN1],
        "country": [a[2] for a in ADMIN1],
        "adm0_a3": [a[3] for a in ADMIN1],
    }
    features = [box_feature(*a[4], fid=a[0]) for a in ADMIN1]
    types = {name: "str" for name in columns}
    return LayerData("admin1", "polygon", columns, ("synthetic",), features=features, types=types)


def _areas():
    columns = {
        "id": [a[0] for a in AREAS],
        "name": [a[1] for a in AREAS],
        "adm0_a3": [a[2] for a in AREAS],
        "type": ["Disputed"] * len(AREAS),
    }
    for view in VIEWS:
        columns[f"adm0_a3_{view}"] = [a[4][view] for a in AREAS]
    features = [box_feature(*a[3], fid=a[0]) for a in AREAS]
    types = {name: "str" for name in columns}
    return LayerData("worldviews", "polygon", columns, ("synthetic",), features=features, types=types)


def _cities(more=()):
    """CITIES, of 100,000 people each, and `more`, each with its population last."""
    cities = [*((*c, 100_000) for c in CITIES), *more]
    columns = {
        "id": [c[0] for c in cities],
        "name": [c[1] for c in cities],
        "country": [c[4] for c in cities],
        "admin1": [""] * len(cities),
        "feature_code": ["PPLA"] * len(cities),
        "population": np.array([c[5] for c in cities], dtype=np.int64),
        "timezone": ["Pacific/Test"] * len(cities),
    }
    lat = np.array([c[2] for c in cities])
    lon = np.array([c[3] for c in cities])
    return LayerData("cities", "point", columns, ("synthetic",), lat=lat, lon=lon)


def write_world(out_dir, dataset=None, cities=()):
    """The world pack as a `.pw` carrying the worldview tables of `dataset` (default DATASET), with
    `cities` (id, name, lat, lon, country, population) beside CITIES."""
    layers = [_countries(), _admin1(), _areas(), _cities(cities)]
    src = write_pack(out_dir / "s2", "world", "2026.11", layers, created=CREATED)
    out = out_dir / "world-2026.11.pw"
    convert(src, out, level=3, worldviews=compile_tables(dataset or DATASET))
    return out
