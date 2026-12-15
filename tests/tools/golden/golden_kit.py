"""A tiny synthetic world pack and e2e folder for the golden-corpus tests: invented places in open
Pacific water, nothing real.

Alphaland (XA) lon -150 .. -149 | Betaland (XB) lon -149 .. -148, both lat 10 .. 11; the Strip
(lat 10.8 .. 11, lon -149 .. -148) is held by XB and claimed by XA.
"""

import json

import numpy as np

from placewise.model import Feature, Outline
from placewise.packs import LayerData, write_pack

CREATED = "2026-11-17T00:00:00Z"
VIEWS = ("xa", "xb")
COUNTRIES = [
    ("iso:XA", "Alphaland", "XA", "XAA", "AAA", (10, -150, 11, -149)),
    ("iso:XB", "Betaland", "XB", "XBB", "BBB", (10, -149, 11, -148)),
]
E2E_TEST = """
POINTS = [("Alpha City", (10.75, -149.5)), ("Beta Town", (10.4, -148.5))]
NOT_POINTS = [(1, 2), (10.5, 200.0), ("a", 1.5)]
STRIP = [10.9, -148.5]
"""
CASES = {"cases": [{"q": "Alpha City", "top": ["geonames:1"]}, {"q": "Beta", "options": {"country": "XB"}}]}


def box(south, west, north, east, fid):
    ring = ((south, west), (south, east), (north, east), (north, west))
    return Feature(outlines=(Outline((ring,)),), id=fid)


def write_world(out_dir):
    columns = {
        "id": [c[0] for c in COUNTRIES],
        "name": [c[1] for c in COUNTRIES],
        "iso2": [c[2] for c in COUNTRIES],
        "iso3": [c[3] for c in COUNTRIES],
        "adm0_a3": [c[4] for c in COUNTRIES],
        "sovereign": [c[1] for c in COUNTRIES],
        **{f"adm0_a3_{v}": [c[4] for c in COUNTRIES] for v in VIEWS},
    }
    countries = LayerData(
        "countries", "polygon", columns, ("synthetic",),
        features=[box(*c[5], c[0]) for c in COUNTRIES], types=dict.fromkeys(columns, "str"),
    )  # fmt: skip
    area = {"id": ["ne:1"], "name": ["Strip"], "adm0_a3": ["BBB"], "type": ["Disputed"]}
    area |= {"adm0_a3_xa": ["AAA"], "adm0_a3_xb": ["BBB"]}
    areas = LayerData(
        "worldviews", "polygon", area, ("synthetic",),
        features=[box(10.8, -149, 11, -148, "ne:1")], types=dict.fromkeys(area, "str"),
    )  # fmt: skip
    cities = LayerData(
        "cities", "point",
        {"id": ["geonames:1", "geonames:2"], "name": ["Alpha City", "Beta Town"], "country": ["XA", "XB"],
         "admin1": ["", ""], "feature_code": ["PPLA", "PPLA"],
         "population": np.full(2, 100_000, dtype=np.int64), "timezone": ["Pacific/Test"] * 2},
        ("synthetic",), lat=np.array([10.75, 10.4]), lon=np.array([-149.5, -148.5]),
    )  # fmt: skip
    return write_pack(out_dir, "world", "2026.11", [countries, areas, cities], created=CREATED)


def write_e2e(out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "test_e2e_places.py").write_text(E2E_TEST, encoding="utf-8")
    (out_dir / "search_quality_cases.json").write_text(json.dumps(CASES), encoding="utf-8")
    return out_dir
