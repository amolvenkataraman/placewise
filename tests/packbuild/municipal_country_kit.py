"""A small made-up country for the municipal_borders tests: four square units around (0, 0), two towns
in each, as a Level, a GeoJSON file and a record."""

import copy
import hashlib
import json

import numpy as np

from packbuild.layer import LayerData, write_pack
from packbuild.municipal_borders.naming import towns
from packbuild.municipal_borders.naming.names import key

# (id, name, province code, province, west, south): one-degree squares sharing a corner at 0, 0
UNITS = (
    ("X001", "Alpha", "P1", "Kota Alpha", -1, -1),
    ("X002", "Beta Lama", "P1", "Kota Alpha", 0, -1),
    ("X003", "San Jose", "P2", "Gamma", -1, 0),
    ("X004", "Hutan", "P2", "Gamma", 0, 0),
)
STEPS = 200  # vertices to a side, off the line by less than the tolerance


def side(a, b):
    """Points from a to b with a small wiggle, the same whichever unit draws the side."""
    (x0, y0), (x1, y1) = sorted((a, b))
    t = np.arange(STEPS) / STEPS
    wiggle = 5e-5 * np.sin(t * 60)
    pts = np.column_stack([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t])
    pts[1:, 0 if x0 == x1 else 1] += wiggle[1:]
    pts = [*pts.round(7).tolist(), [x1, y1]]
    return pts if (x0, y0) == a else pts[::-1]


def square(west, south):
    corners = [(west, south), (west + 1, south), (west + 1, south + 1), (west, south + 1)]
    ring = []
    for a, b in zip(corners, [*corners[1:], corners[0]], strict=True):
        ring += side(a, b)[:-1]
    return [*ring, ring[0]]


def geojson(path):
    """The units as a GeoJSON file; returns its (sha256, size)."""
    doc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"code": i, "name": n, "prov": p, "prov_name": pn},
                "geometry": {"type": "Polygon", "coordinates": [square(w, s)]},
            }
            for i, n, p, pn, w, s in UNITS
        ],
    }
    path.write_text(json.dumps(doc), encoding="utf-8")
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


RECORD = {
    "schema": 1,
    "iso3": "IDN",
    "status": "draft",
    "reasons": ["the unit is the town"],
    "source": {
        "id": "ocha-cod-ab",
        "licence": "CC-BY-3.0-IGO",
        "upstream": "Statistics",
        "date": "2020-01-01",
    },
    "layers": {
        "admin3": {
            "url": "https://example.com/units.geojson",
            "sha256": "0" * 64,
            "size": 1,
            "format": "geojson",
            "id": {"column": "code", "prefix": "codab:"},
            "names": [{"column": "name", "tag": "id"}],
            "type": {"value": "kecamatan"},
        }
    },
    "town": "admin3",
    "filter": {"not_municipal": [{"column": "name", "equals": "Hutan", "why": "a forest"}]},
    "clean": {"strip_suffix": [" Lama"], "accents_from_geonames": True},
    "rollups": [{"by": "prov", "name": "prov_name", "matches": "^Kota (.+)$", "why": "a city's districts"}],
    "known_limits": ["made up"],
}


def record(**changes):
    return copy.deepcopy(RECORD) | changes


# (geonames number, name, lat, lon, kind, population, aliases)
TOWNS = (
    (1, "Alpha", -0.5, -0.5, "PPLA", 900, "Alfa"),
    (2, "Alpha", -0.6, -0.4, "PPL", 5000, ""),
    (3, "Beta", -0.5, 0.5, "PPL", 100, ""),
    (4, "San José", 0.5, -0.5, "PPL", 300, ""),
    (5, "Hutanville", 0.5, 0.5, "PPL", 10, ""),
    (6, "San José", 0.4, -0.4, "PPLX", 800, ""),
)


def known():
    return towns.Towns(
        ids=[f"geonames:{t[0]}" for t in TOWNS],
        name=[t[1] for t in TOWNS],
        lat=np.array([t[2] for t in TOWNS]),
        lon=np.array([t[3] for t in TOWNS]),
        kind=[t[4] for t in TOWNS],
        population=np.array([t[5] for t in TOWNS]),
        keys=[{key(n) for n in (t[1], t[6]) if n} for t in TOWNS],
    )


NATIVE = {TOWNS[0][0]: "アルファ"}  # only in the names table, as the published world pack has it


def world(folder):
    """A stand-in for the published world pack, with only the towns; returns its folder."""
    columns = {
        "id": [f"geonames:{t[0]}" for t in TOWNS],
        "name": [t[1] for t in TOWNS],
        "asciiname": [t[1].replace("é", "e") for t in TOWNS],
        "country": ["ID"] * len(TOWNS),
        "feature_code": [t[4] for t in TOWNS],
        "population": [t[5] for t in TOWNS],
        "aliases": [t[6] for t in TOWNS],
        "former_names": [""] * len(TOWNS),
    }
    lat, lon = [t[2] for t in TOWNS], [t[3] for t in TOWNS]
    layer = LayerData("cities", "point", columns, ("geonames",), lat=lat, lon=lon)
    from packbuild.pack3.convert import convert

    path = write_pack(folder / "dir", "world", "2026.12", [layer], created="2026-12-01T00:00:00Z")
    table = {"cities": {f"geonames:{i}": ("ID", [("ja", n, "local", "wikidata")]) for i, n in NATIVE.items()}}
    convert(path, folder / "world-2026.12.pw", level=1, names=(table, {"ID": ["id"]}, {}))
    return folder
