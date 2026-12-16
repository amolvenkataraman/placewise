"""The admin 2 study packs (never released): `a2-national` (a layer per national portal read from
the archive), `a2-codab` (COD-AB's global admin 2 split into its classes) and `a2-geoboundaries`
(the accepted geoBoundaries files, and China's refused ADM2), with each feature's country."""

import logging
from pathlib import Path

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA3

from ..fetch import fetch
from ..layer import LayerData, write_pack
from ..osm import attr
from ..osm.study import features
from ..sources import url
from .candidates import (
    BLOCKED,
    CODAB,
    GEOBOUNDARIES,
    GEOBOUNDARIES_LAYERS,
    NATIONAL_LAYERS,
    REFUSED,
    REFUSED_LAYERS,
)

log = logging.getLogger(__name__)
VERSION = "2026.12"
TOLERANCE_M = 50.0  # coarser than shipped packs: the cells are 2 km
CODAB_SOURCE, CODAB_ADMIN2, CODAB_METADATA = "ocha-cod-ab", "global_admin2", "global_metadata"
CREATED = "2026-12-16T00:00:00Z"


def alpha2(alpha3):
    c = BY_ALPHA3.get(alpha3)
    return c.alpha2 if c is not None else alpha3


def archived(source, download, cache_dir):
    return fetch(url(source, download), Path(cache_dir) / source, timeout=900, source=source)


def _layer(name, records, names, ids, countries, sources):
    """A polygon LayerData; ids made unique, names as `name_<tag>` columns; rows with no polygon
    (e.g. ABS's "No usual address" LGAs) are left out."""
    keep = [k for k, polys in enumerate(records) if any(len(p) and len(p[0]) >= 4 for p in polys)]
    records, names = [records[k] for k in keep], [names[k] for k in keep]
    ids, countries = [ids[k] for k in keep], [countries[k] for k in keep]
    seen, uniq = {}, []
    for i in ids:
        n = seen[i] = seen.get(i, 0) + 1
        uniq.append(i if n == 1 else f"{i}#{n}")
    feats = features([(polys, fid) for fid, polys in zip(uniq, records, strict=True)], TOLERANCE_M)
    columns = {
        "id": uniq,
        "name": [next((v for v in n.values() if v), "") for n in names],
        "country": countries,
    }
    for tag in sorted({t for n in names for t in n}):
        columns[f"name_{tag}"] = [n.get(tag) or "" for n in names]
    return LayerData(name, "polygon", columns, tuple(sources), features=feats)


def _ogr_layer(path, cache_dir, id_field, *names):
    """Any OGR-readable file (or the .geojson/.shp inside a zip): (polygons, names, ids)."""
    target = _inner(path)
    fields = (id_field, *(f for f, _ in names))
    v, polys = attr._ogr(target, None, fields)
    out_names = [{tag: str(v[f][i] or "") for f, tag in names} for i in range(len(polys))]
    return polys, out_names, [str(x) for x in v[id_field]]


def _inner(path):
    import zipfile

    path = Path(path)
    if path.suffix.lower() != ".zip":
        return str(path)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    for ext in (".geojson", ".shp"):
        found = sorted(n for n in names if n.lower().endswith(ext) and "simplified" not in n.lower())
        if found:  # the main file: the one with most features is not known yet, so the largest name set
            main = [n for n in found if not n.lower().startswith(("town_majia", "village_sanhe"))]
            return f"/vsizip/{path}/{(main or found)[0]}"
    raise ValueError(f"{path.name}: no .geojson or .shp inside")


def build_national(out_dir, cache_dir):
    layers = []
    for spec in NATIONAL_LAYERS:
        path = archived(spec.source, spec.download, cache_dir)
        if spec.reader == "ogr":
            records, names, ids = _ogr_layer(path, cache_dir, spec.args[0], *spec.names)
        else:
            records, names, ids = attr.READERS[spec.reader](path, cache_dir, *spec.args)
        layers.append(
            _layer(spec.alpha3.lower(), records, names, ids, [alpha2(spec.alpha3)] * len(ids), (spec.source,))
        )
        log.info("national %s: %d units", spec.alpha3, len(ids))
    return write_pack(out_dir, "a2-national", VERSION, layers, created=CREATED)


def codab_admin2(cache_dir):
    """{alpha3} of the countries COD-AB's global admin 2 has level-2 units for."""
    import pyogrio

    path = archived(CODAB_SOURCE, CODAB_ADMIN2, cache_dir)
    gdb = f"/vsizip/{path}/global_admin2.gdb"
    _, _, _, v = pyogrio.raw.read(
        gdb, layer="global_admin2", columns=["adm0_pcode", "level"], read_geometry=False
    )
    return {str(a) for a, lv in zip(v[0], v[1], strict=True) if int(lv) == 2}


def build_codab(out_dir, cache_dir, classes):
    """`classes`: {alpha3: class}; one layer per class, level-2 units only."""
    path = archived(CODAB_SOURCE, CODAB_ADMIN2, cache_dir)
    gdb = f"/vsizip/{path}/global_admin2.gdb"
    cols = (
        "adm0_pcode",
        "adm2_pcode",
        "adm2_name",
        "adm2_name1",
        "adm2_name2",
        "lang",
        "lang1",
        "lang2",
        "level",
    )
    layers = []
    for cls in (CODAB, BLOCKED, REFUSED):
        todo = sorted(a for a, c in classes.items() if c == cls)
        if not todo:
            continue
        where = "level = 2 AND adm0_pcode IN ({})".format(", ".join(f"'{a}'" for a in todo))
        v, polys = attr._ogr(gdb, "global_admin2", cols, where=where)
        names = []
        for i in range(len(polys)):
            n = {}
            for name, lang in (("adm2_name", "lang"), ("adm2_name1", "lang1"), ("adm2_name2", "lang2")):
                if v[name][i] and v[lang][i]:
                    n.setdefault(str(v[lang][i]).split("-")[0].lower(), str(v[name][i]))
            names.append(n)
        countries = [alpha2(str(a)) for a in v["adm0_pcode"]]
        layers.append(
            _layer(cls, polys, names, [str(p) for p in v["adm2_pcode"]], countries, (CODAB_SOURCE,))
        )
        log.info("codab %s: %d countries, %d units", cls, len(todo), len(polys))
        del v, polys
    return write_pack(out_dir, "a2-codab", VERSION, layers, created=CREATED)


def build_geoboundaries(out_dir, cache_dir):
    layers = []
    for name, specs in ((GEOBOUNDARIES, GEOBOUNDARIES_LAYERS), (REFUSED, REFUSED_LAYERS)):
        records, names, ids, countries, sources = [], [], [], [], []
        for spec in specs:
            path = archived(spec.source, spec.download, cache_dir)
            r, n, i = _ogr_layer(path, cache_dir, spec.args[0], *spec.names)
            records += r
            names += n
            ids += [f"{spec.alpha3}:{x}" for x in i]
            countries += [alpha2(spec.alpha3)] * len(i)
            sources.append(spec.source)
        layers.append(_layer(name, records, names, ids, countries, dict.fromkeys(sources)))
    return write_pack(out_dir, "a2-geoboundaries", VERSION, layers, created=CREATED)


def build(out_dir, cache_dir, classes):
    """The three study packs in `out_dir` (kept when already built); returns their paths."""
    out_dir = Path(out_dir)
    out = []
    for name, make in (("a2-national", lambda: build_national(out_dir, cache_dir)),
                       ("a2-codab", lambda: build_codab(out_dir, cache_dir, classes)),
                       ("a2-geoboundaries", lambda: build_geoboundaries(out_dir, cache_dir))):  # fmt: skip
        path = out_dir / f"{name}-{VERSION}"
        out.append(path if path.exists() else make())
    return out


def unit_counts(paths):
    """{pack/layer: {country: units}}."""
    from placewise.packs import open_pack

    out = {}
    for p in paths:
        pack = open_pack(p)
        for layer in pack:
            c = np.asarray(layer.column("country"), dtype=object)
            vals, counts = np.unique(c, return_counts=True)
            out[f"{pack.name}/{layer.name}"] = {str(k): int(n) for k, n in zip(vals, counts, strict=True)}
    return out
