"""The OpenStreetMap study's measurements: one packbuild.coverage run with every source in keys of
its class and of their unions (specs_for, keys_of, measure), boundary agreement with the national
references (agreement), and the `-sa` study packs' sizes (sizes).
"""

import unicodedata
import zlib
from pathlib import Path

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.packs import open_pack

from ..coverage import layers as cov_layers
from ..coverage.compute import Coverage
from ..coverage.metrics import share
from . import extract, levels
from .study import (
    BY_CODE,
    CLASSES,
    COUNTRIES,
    DE_FACTO,
    OSM_CLASS,
    OSM_LEVEL,
    OSM_SUB,
    REFERENCES,
    SHIPPED_SPECS,
    UNIONS,
    Countries,
)  # fmt: skip


def specs_for(osm_packs, attr_packs):
    """{"<pack>/<layer>": Spec}, each Spec's layer prefixed with its class."""
    out = {}
    for name, (cls, spec) in SHIPPED_SPECS.items():
        out[name] = _classed(cls, spec)
    for alpha3 in osm_packs:
        names = {"name": cov_layers.LOCAL, "name_en": cov_layers.EN}
        for osm_level in extract.LEVELS:
            level = levels.placewise_level(BY_ALPHA3[alpha3], osm_level)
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


BY_ALPHA3 = {c.alpha3: c.code for c in COUNTRIES}


def keys_of(name, spec, language):
    """The keys a layer's presence feeds: its class's, and every union holding that class; an
    OpenStreetMap level layer also its own admin_level's (OSM_LEVEL), any unit below admin 1's
    (OSM_SUB), and the admin level it stands in for (levels.FILL)."""
    cls, sep, base = spec.layer.partition(":")
    if not sep or cls not in UNIONS:
        return [(spec.layer, spec.level, language)]
    out = [(f"{u}:{base}", spec.level, language) for u in UNIONS[cls]]
    alpha3, _, layer = name.partition("-sa/")
    if layer.startswith("level"):
        osm_level = int(layer.removeprefix("level"))
        for level in levels.filled_levels(BY_ALPHA3.get(alpha3), osm_level):
            out += [(f"{u}:{cov_layers.ADMIN}", level, language) for u in UNIONS[cls]]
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


def measure(packs, specs, batches, codes, policy=None):
    """Run the coverage over `batches` of cells; returns ({code: country doc}, Coverage). `policy`:
    the language policy (default: placewise-data's datasets/languages)."""
    cov = Coverage(packs, views=[], policy=policy, specs=specs, keys_of=keys_of)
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
