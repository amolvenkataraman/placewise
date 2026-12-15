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
"""

import logging
import subprocess
import unicodedata
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.engine import Geocoder
from placewise.packs import open_pack

from .. import gpkg
from ..coverage import layers as cov_layers
from ..coverage.compute import Coverage
from ..coverage.metrics import share
from ..fetch import fetch
from ..layer import LayerData, write_pack
from ..polygons import signed_area, to_features
from ..projection import WORLD_MOLLWEIDE
from ..sources import url
from . import extract, levels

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
        self.geo = Geocoder(packs=[world])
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


# --- attribution-only study packs ----------------------------------------------------------------

# country -> [(level, loader, class)]: the attribution-only admin 2 and 3 no shipped pack has yet
ATTRIBUTION = {
    "CN": [(2, ("codab", "CHN"), BLOCKED)],
    "MA": [(2, ("codab", "MAR"), BLOCKED)],
    "CU": [(2, ("codab", "CUB"), BLOCKED)],
    "TJ": [(2, ("codab", "TJK"), BLOCKED)],
    "PS": [(2, ("codab", "PSE"), ATTR)],
    "KR": [(2, ("codab", "KOR"), ATTR)],
    "BR": [(2, ("codab", "BRA"), ATTR)],
    "MX": [(2, ("codab", "MEX"), ATTR)],
    "JP": [(2, ("n03",), ATTR)],
    "DE": [(2, ("vg250", "vg250_krs"), ATTR), (3, ("vg250", "vg250_gem"), ATTR)],
    "FR": [(2, ("admin_express", "departement"), ATTR), (3, ("admin_express", "commune"), ATTR)],
}
ATTR_SOURCES = {
    "codab": ("ocha-cod-ab", "global_admin2"),
    "n03": ("mlit-ksj-n03", "n03"),
    "vg250": ("bkg-vg250", "vg250"),
    "admin_express": ("ign-admin-express", "admin_express"),
}


def build_attr_packs(out_dir, cache_dir, countries=COUNTRIES, created=None):
    """Write `<alpha3>-attr` for each country ATTRIBUTION lists; returns {alpha3: (path, {level:
    class})}."""
    out = {}
    for c in countries:
        todo = ATTRIBUTION.get(c.code)
        if not todo:
            continue
        layers, classes = [], {}
        for level, (kind, *args), cls in todo:
            source, download = ATTR_SOURCES[kind]
            path = fetch(url(source, download), Path(cache_dir) / source, timeout=900, source=source)
            records, names, ids = READERS[kind](path, cache_dir, *args)
            feats = features([(polys, fid) for fid, polys in zip(ids, records, strict=True)])
            columns = {"id": ids, "name": [next((v for v in n.values() if v), "") for n in names]}
            for tag in sorted({t for n in names for t in n}):
                columns[f"name_{tag}"] = [n.get(tag) or "" for n in names]
            layers.append(LayerData(f"admin{level}", "polygon", columns, (source,), features=feats))
            classes[level] = cls
        out[c.alpha3] = (write_pack(out_dir, f"{c.alpha3}-attr", VERSION, layers, created=created), classes)
    return out


def _ogr(path, layer=None, columns=(), where=None):
    """(field values per column, polygons per row, (lon, lat) rings) with pyogrio (GDAL)."""
    import pyogrio

    meta, _, geometry, values = pyogrio.raw.read(str(path), layer=layer, columns=list(columns), where=where)
    polys = [gpkg._wkb(memoryview(g), 0)[0] if g is not None else [] for g in geometry]
    crs = meta.get("crs") or "EPSG:4326"
    if crs not in ("EPSG:4326", "EPSG:6668", "EPSG:4612", "OGC:CRS84"):
        from pyproj import Transformer

        t = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
        polys = [[[np.column_stack(t.transform(r[:, 0], r[:, 1])) for r in p] for p in row] for row in polys]
    return dict(zip(meta["fields"], values, strict=True)), polys  # in the layer's order, not `columns`'


def _codab(path, cache_dir, alpha3):
    gdb = f"/vsizip/{path}/global_admin2.gdb"
    # the filtered column must be read too: GDAL's OpenFileGDB driver returns no rows otherwise
    cols = ("adm0_pcode", "adm2_pcode", "adm2_name", "adm2_name1", "adm2_name2", "lang", "lang1", "lang2")
    v, polys = _ogr(gdb, "global_admin2", cols, where=f"adm0_pcode = '{alpha3}'")
    names = []
    for i in range(len(polys)):
        n = {}
        for name, lang in (("adm2_name", "lang"), ("adm2_name1", "lang1"), ("adm2_name2", "lang2")):
            if v[name][i] and v[lang][i]:
                n[str(v[lang][i]).split("-")[0].lower()] = str(v[name][i])
        names.append(n)
    return polys, names, [str(p) for p in v["adm2_pcode"]]


def _n03(path, cache_dir):
    """MLIT N03 municipalities, the wards of each designated city (政令市) joined into the city, as
    OpenStreetMap's admin_level 7 has them."""
    v, polys = _ogr(f"/vsizip/{path}/N03-20260101.shp", None, ("N03_001", "N03_004", "N03_005", "N03_007"))
    groups = {}
    for i, rings in enumerate(polys):
        muni, ward, code = (v[k][i] for k in ("N03_004", "N03_005", "N03_007"))
        if not code:  # unassigned territory (所属未定地)
            continue
        key = f"{code[:2]}-{muni}" if ward else code
        g = groups.setdefault(key, {"name": muni or "", "polys": []})
        g["polys"] += rings
    keys = sorted(groups)
    return [groups[k]["polys"] for k in keys], [{"ja": groups[k]["name"]} for k in keys], keys


def _vg250(path, cache_dir, layer):
    gpk = f"/vsizip/{path}/vg250_ebenen_0101/DE_VG250.gpkg"
    v, polys = _ogr(gpk, layer, ("ARS", "GEN"), where="GF = 4")
    return polys, [{"de": g} for g in v["GEN"]], [str(a) for a in v["ARS"]]


def _admin_express(path, cache_dir, layer):
    folder = Path(cache_dir) / "ign-admin-express" / "extracted"
    found = sorted(folder.rglob("*.gpkg")) if folder.exists() else []
    if not found:
        folder.mkdir(parents=True, exist_ok=True)
        subprocess.run(["7z", "e", "-y", f"-o{folder}", str(path), "*.gpkg", "-r"], check=True,
                       stdout=subprocess.DEVNULL)  # fmt: skip
        found = sorted(folder.rglob("*.gpkg"))
    import pyogrio

    names = {n.lower(): n for n, _ in pyogrio.list_layers(str(found[0]))}
    v, polys = _ogr(found[0], names[layer], ("code_insee", "nom_officiel"))
    return polys, [{"fr": n} for n in v["nom_officiel"]], [str(c) for c in v["code_insee"]]


READERS = {"codab": _codab, "n03": _n03, "vg250": _vg250, "admin_express": _admin_express}


# --- measurement ---------------------------------------------------------------------------------


def specs_for(osm_packs, attr_packs):
    """{"<pack>/<layer>": Spec}, each Spec's layer prefixed with its class."""
    out = {}
    for name, (cls, spec) in SHIPPED_SPECS.items():
        out[name] = _classed(cls, spec)
    by_alpha3 = {c.alpha3: c.code for c in COUNTRIES}
    for alpha3 in osm_packs:
        names = {"name": cov_layers.LOCAL, "name_en": cov_layers.EN}
        for osm_level in extract.LEVELS:
            level = levels.placewise_level(by_alpha3[alpha3], osm_level)
            out[f"{alpha3}-sa/level{osm_level}"] = (
                cov_layers.Spec(f"{OSM_CLASS}:{cov_layers.ADMIN}", level, names) if level in (2, 3)
                else cov_layers.Spec(f"{OSM_CLASS}:{OSM_LEVEL}", osm_level, names)
            )  # fmt: skip
        out[f"{alpha3}-sa/places"] = cov_layers.Spec(f"{OSM_CLASS}:{cov_layers.LOCALITY}", names=names,
                                                     reach_km="reach_km")  # fmt: skip
    for alpha3, (path, classes) in attr_packs.items():
        pack = open_pack(path)
        for level, cls in classes.items():
            layer = pack[f"admin{level}"]
            names = {f: f.removeprefix("name_") for f in layer.fields if f.startswith("name_")}
            out[f"{alpha3}-attr/admin{level}"] = cov_layers.Spec(f"{cls}:{cov_layers.ADMIN}", level, names)
    return out


def _classed(cls, spec):
    return cov_layers.Spec(f"{cls}:{spec.layer}", spec.level, spec.names, spec.reach_km, spec.spatial)


def keys_of(name, spec, language):
    """The keys a layer's presence feeds: its class's, and every union holding that class; an
    OpenStreetMap level layer also its own admin_level's (OSM_LEVEL)."""
    cls, sep, base = spec.layer.partition(":")
    if not sep or cls not in UNIONS:
        return [(spec.layer, spec.level, language)]
    out = [(f"{u}:{base}", spec.level, language) for u in UNIONS[cls]]
    _, _, layer = name.partition("-sa/")
    if layer.startswith("level"):
        osm_level = int(layer.removeprefix("level"))
        out.append((OSM_LEVEL, osm_level, language))
        if osm_level >= 5:
            out.append((OSM_SUB, None, language))
    return out


def boxes(world, codes):
    """(south, west, north, east) of the countries' polygons in the world pack."""
    wv = Countries(world).wv
    layer = world[lookup_const.COUNTRIES]
    b = np.asarray(layer.bboxes())
    out = []
    for row, code in enumerate(wv.code):
        if code in codes:
            out.append(tuple(b[row]))
    return out


def within(cells, bboxes):
    keep = np.zeros(len(cells), dtype=bool)
    for south, west, north, east in bboxes:
        lat_ok = (cells.lat >= south) & (cells.lat <= north)
        lon_ok = (cells.lon >= west) & (cells.lon <= east) if west <= east else (
            (cells.lon >= west) | (cells.lon <= east))  # fmt: skip
        keep |= lat_ok & lon_ok
    return keep


KEYS = (("admin", 2), ("admin", 3), ("locality", None))
LANGS = (cov_layers.ANY, cov_layers.LOCAL, cov_layers.EN)


def measure(packs, specs, batches, codes):
    """Run the coverage over `batches` of cells; returns ({code: country doc}, Coverage)."""
    cov = Coverage(packs, views=[], specs=specs, keys_of=keys_of)
    cov.run(batches)
    pop, area = cov.pop[DE_FACTO], cov.area[DE_FACTO]
    ps, as_ = pop.shares(), area.shares()
    index = {k: i for i, k in enumerate(cov.keys)}
    out = {}
    for code in codes:
        if code not in cov.codes:
            continue
        g = cov.codes.index(code)
        shares = {}
        for cls in CLASSES:
            for base, level in KEYS:
                for lang in LANGS:
                    i = index.get((f"{cls}:{base}", level, lang))
                    name = cov_layers.key_name(f"{cls}:{base}", level, lang)
                    shares[name] = [_r(ps[g, i]), _r(as_[g, i])] if i is not None else [0.0, 0.0]
        by_level = {}
        for osm_level in (*extract.LEVELS, None):
            for lang in (cov_layers.ANY, cov_layers.LOCAL):
                i = index.get((OSM_LEVEL, osm_level, lang) if osm_level else (OSM_SUB, None, lang))
                if i is not None and ps[g, i]:
                    by_level[f"{osm_level or 'sub'}:{lang}"] = [_r(ps[g, i]), _r(as_[g, i])]
        out[code] = {"population": round(float(pop.total[g])), "land_km2": round(float(area.total[g]), 1),
                     "shares": shares, "osm_levels": by_level}  # fmt: skip
    return out, cov


def _r(v):
    return None if v is None else round(float(v), 6)


def agreement(packs, batches):
    """Boundary agreement of each REFERENCES entry with the OSM study pack's units: [doc]."""
    by_name = {p.name: p for p in packs}

    def layer_of(name):
        pack, _, layer = name.partition("/")
        p = by_name.get(pack)
        return p[layer] if p is not None and layer in p else None

    refs = []
    for code, level, ref in REFERENCES:
        osm = layer_of(osm_layer(code, level))
        r = layer_of(ref)
        if osm is not None and r is not None:
            refs.append({"code": code, "level": level, "ref": ref, "osm": osm, "layer": r, "pairs": {}})
    for cells in batches:
        w = np.column_stack([cells.population, cells.area, np.ones(len(cells))])
        for e in refs:
            b = e["layer"].bboxes()
            box = (b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max())
            keep = within(cells, [box])
            if not keep.any():
                continue
            lat, lon = cells.lat[keep], cells.lon[keep]
            rh = np.atleast_1d(e["layer"].query(lat, lon))
            oh = np.atleast_1d(e["osm"].query(lat, lon))
            ok = rh >= 0
            pair = rh[ok].astype(np.int64) * (e["osm"].count + 1) + (oh[ok] + 1)
            uniq, inv = np.unique(pair, return_inverse=True)
            sums = np.zeros((len(uniq), 3))
            np.add.at(sums, inv, w[keep][ok])
            for p, s in zip(uniq.tolist(), sums, strict=True):
                e["pairs"][p] = e["pairs"].get(p, 0) + s
    return [_agreement_doc(e) for e in refs]


def osm_layer(code, level):
    """ "<alpha3>-sa/level<N>": the study pack layer that is placewise's admin `level` in a country."""
    return f"{BY_CODE[code].alpha3}-sa/level{levels.LEVELS.get(code, {}).get(level)}"


def _agreement_doc(e):
    n = e["osm"].count + 1
    pairs = np.array(sorted(e["pairs"]), dtype=np.int64)
    w = np.array([e["pairs"][p] for p in pairs.tolist()]) if len(pairs) else np.zeros((0, 3))
    ref, osm = pairs // n, pairs % n - 1
    # mutual best match, by population (cells break ties where nobody lives)
    score = w[:, 0] + 1e-9 * w[:, 2]
    best_osm, best_ref = {}, {}
    for r, o, s in zip(ref.tolist(), osm.tolist(), score.tolist(), strict=True):
        if o >= 0 and s > best_osm.get(r, (None, -1))[1]:
            best_osm[r] = (o, s)
        if o >= 0 and s > best_ref.get(o, (None, -1))[1]:
            best_ref[o] = (r, s)
    partner = {r: o for r, (o, _) in best_osm.items() if best_ref.get(o, (None,))[0] == r}
    agreed = np.array(
        [partner.get(r) == o for r, o in zip(ref.tolist(), osm.tolist(), strict=True)], dtype=bool
    )
    g = share(w[agreed].sum(axis=0), w.sum(axis=0)) if len(w) else [None] * 3
    answered = osm >= 0
    gw = share(w[agreed].sum(axis=0), w[answered].sum(axis=0)) if answered.any() else [None] * 3
    ref_names = _local_names(e["layer"])
    osm_names = e["osm"].column("name")
    named = [(_norm(ref_names[r]), _norm(osm_names[o] or "")) for r, o in partner.items() if ref_names[r]]
    same = [a == b for a, b in named]
    # one name inside the other: "München" and "Landkreis München", "Paris" and "Paris 1er Arrondissement"
    within_ = [bool(b) and (a in b or b in a) for a, b in named]
    return {
        "country": e["code"], "level": e["level"], "reference": e["ref"],
        "osm": osm_layer(e["code"], e["level"]),
        "population": _r(g[0]), "area": _r(g[1]), "cell_share": _r(g[2]),
        "where_osm_answers": {"population": _r(gw[0]), "area": _r(gw[1]), "cell_share": _r(gw[2])},
        "reference_units": int(e["layer"].count), "osm_units": int(e["osm"].count),
        "matched_units": len(partner),
        "matched_names_equal": _r(share(sum(same), len(same))) if same else None,
        "matched_names_contained": _r(share(sum(within_), len(within_))) if within_ else None,
    }  # fmt: skip


def _local_names(layer):
    for f in ("name_ja", "name_de", "name_fr", "local_name", "name"):
        if f in layer.fields:
            return layer.column(f)
    return [""] * layer.count


def _norm(s):
    return unicodedata.normalize("NFKC", s or "").casefold().strip()


def sizes(paths):
    """{alpha3: {"bytes", "deflate", "layers": {layer: {"bytes", "deflate"}}}} of the `-sa` study
    packs: bytes on disk, and zlib level 6 of every file, a stand-in for schema 3's zstd frames."""
    out = {}
    for alpha3, path in sorted(paths.items()):
        doc = {"bytes": 0, "deflate": 0, "layers": {}}
        for f in sorted(Path(path).rglob("*")):
            if not f.is_file():
                continue
            data = f.read_bytes()
            raw, packed = len(data), len(zlib.compress(data, 6))
            doc["bytes"] += raw
            doc["deflate"] += packed
            top = f.relative_to(path).parts[0]
            if top.startswith("level") or top == "places":
                layer = doc["layers"].setdefault(top, {"bytes": 0, "deflate": 0})
                layer["bytes"] += raw
                layer["deflate"] += packed
        out[alpha3] = doc
    return out
