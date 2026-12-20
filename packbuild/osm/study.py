"""The OpenStreetMap study (placewise-data#10): what OSM adds over the attribution-only sources.

1. **Study packs**, built locally and never released (packbuild.release refuses any pack with
   ODbL inputs unless it is named `-sa`, and these live outside the release folder):
   - `<alpha3>-sa`: the country's OpenStreetMap administrative units, a layer per admin_level
     (`level4` ... `level9`; packbuild.osm.levels says which is placewise's admin 2 and 3), and its
     settlements (place=city, town, village, hamlet), each unit given to the country the engine
     answers at a point inside it;
   - `<alpha3>-attr`: the attribution-only admin 2 and admin 3 that no shipped pack has yet (COD-AB,
     MLIT N03, BKG VG250, IGN ADMIN EXPRESS), read from the archive.
2. **Coverage**: one packbuild.coverage run over the study countries' cells, with every source in
   keys of its class (CLASSES) and their unions, so the numbers are packbuild coverage's own:
   population- and area-weighted shares per country and key (packbuild/coverage/metrics.py).
3. **Agreement** with the national references (US, CA, IN, JP, DE, FR): each reference unit is
   paired with the OSM unit holding most of its people, when that OSM unit's people are likewise
   mostly in it (a mutual best match); the agreement G of metrics.Agreement is then the share of
   the reference's people (land, cells) whose OSM unit is their reference unit's partner.
4. **Sizes** of the `-sa` study packs, for the asset budget.

This module holds the countries and the `-sa` packs; packbuild.osm.attr the `-attr` packs;
packbuild.osm.measure the coverage, agreement and sizes.
"""

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.engine import Geocoder
from placewise.model import Settings

from ..coverage import layers as cov_layers
from ..fetch import fetch
from ..layer import LayerData, write_pack
from ..polygons import signed_area, to_features
from ..projection import WORLD_MOLLWEIDE
from ..sources import url
from . import extract

log = logging.getLogger(__name__)
OSM = "openstreetmap"
VERSION = "2026.12"  # the study packs' version; they are never released
TOLERANCE_M = 10.0  # outline simplification, as the national admin packs (StatCan, PAD-US)
# a settlement names the cells this near it (the study's own choice: GeoNames' cities get 30 km)
REACH_KM = {"city": 10.0, "town": 5.0, "village": 2.0, "hamlet": 1.0}
DE_FACTO = lookup_const.DE_FACTO


@dataclass(frozen=True)
class Country:
    code: str  # the engine's country code (ISO 3166-1 alpha-2)
    alpha3: str
    downloads: tuple  # the registry's openstreetmap downloads holding it
    group: str  # why it is in the study


CHINA, GAP, FLAGGED, MARKET, REFERENCE = (
    "china family",
    "no licensable admin 2",
    "admin 2 publish-blocked (COD-AB provenance)",
    "large market",
    "large market with a national reference",
)
USA = ("usa_midwest", "usa_northeast", "usa_south", "usa_west")
COUNTRIES = (
    Country("CN", "chn", ("chn",), CHINA),
    Country("HK", "hkg", ("hkg", "chn"), CHINA),
    Country("MO", "mac", ("mac", "chn"), CHINA),
    Country("TW", "twn", ("twn",), CHINA),
    Country("RU", "rus", ("rus",), GAP),
    Country("IR", "irn", ("irn",), GAP),
    Country("DZ", "dza", ("dza",), GAP),
    Country("AE", "are", ("are",), GAP),
    Country("IL", "isr", ("isr_pse",), GAP),
    Country("PS", "pse", ("isr_pse",), GAP),
    Country("JO", "jor", ("jor",), GAP),
    Country("GE", "geo", ("geo",), GAP),
    Country("AL", "alb", ("alb",), GAP),
    Country("XK", "kos", ("kos",), GAP),
    Country("NI", "nic", ("nic",), GAP),
    Country("TM", "tkm", ("tkm",), GAP),
    Country("MA", "mar", ("mar",), FLAGGED),
    Country("CU", "cub", ("cub",), FLAGGED),
    Country("TJ", "tjk", ("tjk",), FLAGGED),
    Country("KR", "kor", ("kor",), MARKET),
    Country("BR", "bra", ("bra",), MARKET),
    Country("MX", "mex", ("mex",), MARKET),
    Country("US", "usa", USA, REFERENCE),
    Country("CA", "can", ("can",), REFERENCE),
    Country("IN", "ind", ("ind",), REFERENCE),
    Country("JP", "jpn", ("jpn",), REFERENCE),
    Country("DE", "deu", ("deu",), REFERENCE),
    Country("FR", "fra", ("fra",), REFERENCE),
)
BY_CODE = {c.code: c for c in COUNTRIES}

# source classes, each with keys of its own ("<class>:admin", 2, language), and the unions
ATTR, BLOCKED, OSM_CLASS = "attr", "blocked", "osm"
OSM_LEVEL = "osm-level"  # keys ("osm-level", admin_level, language): every OpenStreetMap level
# key ("osm-sub", None, language): any OpenStreetMap unit below admin 1 (admin_level 5 and deeper), so a
# level a country skips (China's four municipalities have no prefecture level) is told from a gap
OSM_SUB = "osm-sub"
UNIONS = {ATTR: ("attr", "attr+osm", "attr+blocked", "all"), BLOCKED: ("blocked", "attr+blocked", "all"),
          OSM_CLASS: ("osm", "attr+osm", "all")}  # fmt: skip
CLASSES = {
    "attr": "attribution-only sources publishable today",
    "blocked": "attribution-only sources whose inputs are publish-blocked (sources.lock.json): COD-AB's "
    "CHN, CUB, MAR and TJK, and the ind pack (LGD)",
    "osm": "OpenStreetMap (ODbL), the <alpha3>-sa study packs",
    "attr+osm": "attr or osm",
    "attr+blocked": "attr or blocked",
    "all": "attr, blocked or osm",
}
# the shipped packs measured beside the study packs, and the class of each layer they answer
SHIPPED = ("world", "world-towns", "usa", "can", "ind")
SHIPPED_SPECS = {
    "world/cities": (ATTR, cov_layers.Spec(cov_layers.LOCALITY, reach_km=lookup_const.CITY_RADIUS_KM)),
    "world-towns/towns": (ATTR, cov_layers.Spec(cov_layers.LOCALITY)),
    "usa/places": (ATTR, cov_layers.Spec(cov_layers.LOCALITY)),
    "usa/counties": (ATTR, cov_layers.Spec(cov_layers.ADMIN, 2)),
    "can/cd": (ATTR, cov_layers.Spec(cov_layers.ADMIN, 2)),
    "can/csd": (ATTR, cov_layers.Spec(cov_layers.ADMIN, 3)),
    "ind/districts": (BLOCKED, cov_layers.Spec(cov_layers.ADMIN, 2)),
    "ind/cities": (
        BLOCKED,
        cov_layers.Spec(cov_layers.LOCALITY, names={"name": cov_layers.EN, "local_name": cov_layers.LOCAL}),
    ),
}
# the references boundary agreement is measured against: (country, level, "<pack>/<layer>")
REFERENCES = (
    ("US", 2, "usa/counties"),
    ("CA", 2, "can/cd"),
    ("CA", 3, "can/csd"),
    ("IN", 2, "ind/districts"),
    ("JP", 2, "jpn-attr/admin2"),
    ("DE", 2, "deu-attr/admin2"),
    ("DE", 3, "deu-attr/admin3"),
    ("FR", 2, "fra-attr/admin2"),
    ("FR", 3, "fra-attr/admin3"),
)


# --- OpenStreetMap study packs -------------------------------------------------------------------


def archived(download, cache_dir):
    """The archived extract of an openstreetmap download (checked against sources.lock.json)."""
    return fetch(url(OSM, download), Path(cache_dir) / OSM, timeout=3600, source=OSM)


def cut_of(download, cache_dir):
    """The cut (packbuild.osm.extract.cut) of a download, made once per archived file."""
    src = archived(download, cache_dir)
    from ..archive import digest

    sha, _ = digest(src)
    dst = Path(cache_dir) / "osm-cut" / f"{download}-{sha[:12]}.osm.pbf"
    return dst if dst.exists() else extract.cut(src, dst)


class Countries:
    """The engine's country (de facto) at points, from the world pack."""

    def __init__(self, world):
        self.geo = Geocoder(packs=[world], settings=Settings())
        self.admin = self.geo.admin
        self.wv = self.admin.worldviews

    def at(self, lat, lon):
        lat, lon = np.atleast_1d(np.asarray(lat, float)), np.atleast_1d(np.asarray(lon, float))
        a = {}
        self.admin.answer(a, lat, lon, (DE_FACTO,))
        codes = np.array(self.wv.code, dtype=object)
        rows = a["view"]
        return np.where(rows >= 0, codes[np.maximum(rows, 0)], "")


def build_osm_packs(out_dir, world, cache_dir, countries=COUNTRIES, created=None):
    """Write `<alpha3>-sa` for each country; returns {alpha3: path}."""
    wanted = {c.code for c in countries}
    where = Countries(world)
    units = {c.code: {lvl: {} for lvl in extract.LEVELS} for c in countries}  # code -> level -> id -> Area
    places = {c.code: {} for c in countries}
    downloads = sorted({d for c in countries for d in c.downloads})
    for d in downloads:
        areas, pts = extract.read(cut_of(d, cache_dir))
        if areas:
            reps = np.array([extract.representative_point(a.polygons) for a in areas])
            codes = where.at(reps[:, 1], reps[:, 0])
            for a, code in zip(areas, codes, strict=True):
                if code in wanted:
                    units[code][a.level][a.osm_id] = a
        pts = [p for p in pts if p.place in extract.SETTLEMENTS]
        if pts:
            codes = where.at([p.lat for p in pts], [p.lon for p in pts])
            for p, code in zip(pts, codes, strict=True):
                if code in wanted:
                    places[code][p.osm_id] = p
    out = {}
    for c in countries:
        layers, counts = [], {}
        for level in extract.LEVELS:
            found = sorted(units[c.code][level].values(), key=lambda a: a.osm_id)
            if found:
                layers.append(_osm_admin_layer(f"level{level}", found))
                counts[str(level)] = len(found)
        found = sorted(places[c.code].values(), key=lambda p: p.osm_id)
        if found:
            layers.append(_osm_places_layer(found))
        if not layers:
            log.warning("%s: nothing from OpenStreetMap", c.code)
            continue
        about = {"study": "placewise-data#10", "osm_admin_levels": counts}
        out[c.alpha3] = write_pack(out_dir, f"{c.alpha3}-sa", VERSION, layers, created=created, about=about)
    return out


def _names(tags):
    n = sum(1 for k in tags if k.startswith("name:"))
    return tags.get("name", ""), tags.get("name:en", ""), n


def _osm_admin_layer(name, areas):
    feats = features([(a.polygons, f"r{a.osm_id}") for a in areas])
    local, en, count = zip(*(_names(a.tags) for a in areas), strict=True)
    columns = {
        "id": [f"r{a.osm_id}" for a in areas],
        "name": list(local),
        "name_en": list(en),
        "names": np.array(count, dtype=np.int32),
        "osm_level": np.array([a.level for a in areas], dtype=np.int32),
        "iso": [a.tags.get("ISO3166-2", "") for a in areas],
        "wikidata": [a.tags.get("wikidata", "") for a in areas],
    }
    return LayerData(name, "polygon", columns, (OSM,), features=feats)


def _osm_places_layer(places):
    local, en, count = zip(*(_names(p.tags) for p in places), strict=True)
    pop = []
    for p in places:
        try:
            pop.append(int(float(p.tags.get("population", "").replace(",", "").replace(" ", ""))))
        except ValueError:
            pop.append(-1)
    columns = {
        "id": [f"n{p.osm_id}" for p in places],
        "name": list(local),
        "name_en": list(en),
        "names": np.array(count, dtype=np.int32),
        "place": [p.place for p in places],
        "population": np.array(pop, dtype=np.int64),
        "reach_km": np.array([REACH_KM[p.place] for p in places], dtype=np.float64),
    }
    lat = np.array([p.lat for p in places])
    lon = np.array([p.lon for p in places])
    return LayerData("places", "point", columns, (OSM,), lat=lat, lon=lon, nulls={"population": -1})


def features(records, tolerance_m=TOLERANCE_M):
    """placewise Features from [(polygons, id)], each polygon a list of (n, 2) (lon, lat) rings shell
    first: projected to World Mollweide (equal-area, so the tolerance is metres on the ground),
    shells turned clockwise and holes counter-clockwise (packbuild.polygons' convention), then
    simplified and unprojected by packbuild.polygons.to_features."""
    flat = []
    for k, (polygons, _) in enumerate(records):
        for poly in polygons:
            for j, ring in enumerate(poly):
                flat.append((k, j == 0, np.asarray(ring, dtype=np.float64)))
    out_rings = [[] for _ in records]
    batch, size = [], 0
    for item in [*flat, None]:
        if item is not None:
            batch.append(item)
            size += len(item[2])
        if batch and (item is None or size >= 2_000_000):
            pts = np.vstack([r for _, _, r in batch])
            x, y = WORLD_MOLLWEIDE.forward(pts[:, 0], pts[:, 1])
            xy = np.column_stack([x, y])
            at = 0
            for k, shell, r in batch:
                ring = xy[at : at + len(r)]
                at += len(r)
                if shell != (signed_area(ring) < 0):
                    ring = ring[::-1]
                out_rings[k].append(ring)
            batch, size = [], 0
    return to_features([(rings, fid) for rings, (_, fid) in zip(out_rings, records, strict=True)],
                       tolerance_m, WORLD_MOLLWEIDE)  # fmt: skip
