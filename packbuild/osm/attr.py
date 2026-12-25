"""The attribution-only study packs (`<alpha3>-attr`): the admin 2 and admin 3 no shipped pack has
yet (OCHA COD-AB's global admin 2, MLIT N03 with each designated city's wards joined, BKG VG250
Kreise and Gemeinden, IGN ADMIN EXPRESS départements and communes), read from the archive, for
packbuild.osm.measure to set beside OpenStreetMap. Never released.
"""

import subprocess
from pathlib import Path

import numpy as np

from .. import gpkg
from ..fetch import fetch
from ..layer import LayerData, write_pack
from ..sources import url
from .study import ATTR, BLOCKED, COUNTRIES, VERSION, features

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


def _ogr(path, layer=None, columns=(), where=None, encoding=None):
    """(field values per column, polygons per row, (lon, lat) rings) with pyogrio (GDAL)."""
    import pyogrio

    meta, _, geometry, values = pyogrio.raw.read(
        str(path), layer=layer, columns=list(columns), where=where, encoding=encoding
    )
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
