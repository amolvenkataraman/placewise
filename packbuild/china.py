"""`python -m packbuild.china`: the China family's packs, `twn`, `hkg`, `chn` and `mac` (placewise#24).

Each answers with its own subdivisions; the default worldview keeps Hong Kong, Macao and Taiwan
separate, and the CN view reports them in China while their units still answer (the engine's admin
2 rule follows the de facto ground, naming/admin2.rs). Sources (placewise-data
research/china-family.md):

- `twn`: `counties` (22), `admin2` (368 townships, districts and cities) and `villages` (7,781
  named) from NLSC, MOI (`nlsc-taiwan-boundaries`, OGDL-Taiwan-1.0), with its official English;
- `hkg`: `districts` (18), Natural Earth's admin 1 (public domain) with local names curated in
  placewise-data (`datasets/names/hkg.json`, CC BY 4.0);
- `chn`: `provinces` (31 and the Paracel Islands), Natural Earth's admin 1 with its `name_zh`;
- `mac`: none; only OpenStreetMap has Macao's parishes (ODbL): `--with-osm` builds `mac-sa`.

Switches for local measurement only: `--with-blocked` adds `chn`'s prefecture level (`admin2`) from
COD-AB's CHN (FAO GAUL; publish-blocked until the maintainer signs off), and `--with-osm STUDY_DIR`
builds `<name>-sa` packs from packbuild.osm's study packs (China's prefectures as `admin2` and
counties as `admin3`, Macao's parishes as `admin2`), share-alike and so never in the attribution
packs. Their outputs go in the folder given; packbuild.release refuses both.
"""

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np

from . import datasets, lockfile
from .admin2 import candidates as cand
from .admin2 import packs as a2
from .admin2 import study
from .admin2 import units as read
from .fetch import DEFAULT_CACHE, fetch, unzip
from .layer import LayerData
from .names import LayerNames, Rank
from .names import build as build_names
from .osm import attr
from .osm.study import features
from .sources import naturalearth, url

log = logging.getLogger("packbuild.china")
VERSION = a2.VERSION
CREATED = a2.CREATED
TOLERANCE_M = 10.0  # national boundary files, as the StatCan and OSM study packs
NLSC = "nlsc-taiwan-boundaries"
TW, HK, MO, CN = "zh-Hant-TW", "zh-Hant-HK", "zh-Hant-MO", "zh-Hans"
ABOUT = {"kind": "country", "fallback": ["world"]}
# Taiwan's township-level units by the last character of their name (地方制度法)
TW_TOWN_TYPES = {
    "區": "district",
    "鄉": "rural township",
    "鎮": "urban township",
    "市": "county-administered city",
}
TW_SPECIAL = frozenset(("63000", "64000", "65000", "66000", "67000", "68000"))  # 直轄市
ADMIN1_RANK = Rank(base=0.6)


# --- Taiwan -------------------------------------------------------------------------------------------


def _nlsc(download, cache_dir, shp, fields, where=None):
    path = study.archived(NLSC, download, cache_dir)
    return attr._ogr(f"/vsizip/{path}/{shp}.shp", None, fields, where=where)


SAME_PIECE_DEG = 1e-3  # an exclave file's piece whose outer ring's box is within this of one the unit has


def _merge_exclave(main_v, main_polys, extra_v, extra_polys, code_field):
    """Add each exclave file row's polygons to the main file's row with the same code (Sanhe
    village and its township, Majia, are drawn in two pieces, the second in a file of its own,
    which may repeat the first); a code the main file lacks is appended as a row. The rows
    touched move first: NLSC's main files draw the exclave's ground in Changzhi township's Fanhua
    village, and the engine answers the first unit containing a point (naming/admin2.rs)."""
    codes = [str(c) for c in main_v[code_field]]
    touched = []

    def box(polygon):
        ring = np.asarray(polygon[0], dtype=np.float64)
        return np.concatenate([ring.min(axis=0), ring.max(axis=0)])

    def same(a, b):  # the same piece, maybe digitised a little apart (the files' editions differ)
        return bool(np.abs(box(a) - box(b)).max() < SAME_PIECE_DEG)

    for i, polys in enumerate(extra_polys):
        code = str(extra_v[code_field][i])
        touched.append(code)
        if code in codes:
            have = list(main_polys[codes.index(code)])
            have += [p for p in polys if not any(same(p, h) for h in have)]
            main_polys[codes.index(code)] = have
            log.info("twn: %s's exclave merged into its unit", code)
        else:
            for k in main_v:
                main_v[k] = [*main_v[k], extra_v[k][i]]
            main_polys.append(polys)
            codes.append(code)
            log.info("twn: %s added from its exclave file", code)
    order = sorted(range(len(codes)), key=lambda k: codes[k] not in touched)  # stable
    return {k: [v[j] for j in order] for k, v in main_v.items()}, [main_polys[j] for j in order]


def twn(cache_dir, tolerance_m=TOLERANCE_M):
    cv, cp = _nlsc("county", cache_dir, "COUNTY_MOI_1140318", ("COUNTYCODE", "COUNTYNAME", "COUNTYENG"))
    tf = ("TOWNCODE", "TOWNNAME", "TOWNENG", "COUNTYCODE")
    tv, tp = _nlsc("town", cache_dir, "TOWN_MOI_1140318", tf)
    xv, xp = _nlsc("town", cache_dir, "Town_Majia_Sanhe", tf)
    tv, tp = _merge_exclave(tv, tp, xv, xp, "TOWNCODE")
    vf = ("VILLCODE", "VILLNAME", "VILLENG", "TOWNCODE", "COUNTYCODE")
    vv, vp = _nlsc("village", cache_dir, "VILLAGE_NLSC_1151126", vf)
    yv, yp = _nlsc("village", cache_dir, "Village_Sanhe", vf)
    vv, vp = _merge_exclave(vv, vp, yv, yp, "VILLCODE")

    def s(v, k, i):
        x = v[k][i]
        return "" if x is None else str(x).strip()

    counties = _polygon_layer(
        "counties",
        [(cp[i], f"nlsc:{s(cv, 'COUNTYCODE', i)}", {"en": s(cv, "COUNTYENG", i), TW: s(cv, "COUNTYNAME", i)},
          {"type": "special municipality" if s(cv, "COUNTYCODE", i) in TW_SPECIAL
           else "city" if s(cv, "COUNTYNAME", i).endswith("市") else "county", "country": "TW"})
         for i in range(len(cp))],
        tolerance_m,
    )  # fmt: skip
    towns = _polygon_layer(
        a2.LAYER,
        [(tp[i], f"nlsc:{s(tv, 'TOWNCODE', i)}", {"en": s(tv, "TOWNENG", i), TW: s(tv, "TOWNNAME", i)},
          {"type": TW_TOWN_TYPES.get(s(tv, "TOWNNAME", i)[-1:], ""), "country": "TW",
           "county": f"nlsc:{s(tv, 'COUNTYCODE', i)}"})
         for i in range(len(tp))],
        tolerance_m,
    )  # fmt: skip
    villages = []
    for i in range(len(vp)):
        code = s(vv, "VILLCODE", i)
        if not code or not s(vv, "VILLNAME", i):
            continue  # unassigned ground (a river bed, a reservoir) carries no village
        villages.append(
            (vp[i], f"nlsc:{code}", {"en": s(vv, "VILLENG", i), TW: s(vv, "VILLNAME", i)},
             {"country": "TW", "township": f"nlsc:{s(vv, 'TOWNCODE', i)}"})
        )  # fmt: skip
    village_layer = _polygon_layer("villages", villages, tolerance_m)
    log.info("twn: %d counties, %d townships, %d villages", len(cp), len(tp), len(villages))
    layers = [counties, towns, village_layer]
    specs = [
        LayerNames("counties", "admin1", aliases=(a2.tag_field(TW),), rank=ADMIN1_RANK),
        a2.name_spec(towns),
        LayerNames("villages", "sublocality", aliases=(a2.tag_field(TW),), rank=Rank(base=0.2)),
    ]
    return layers, specs, {"covers": ["TW"]}


def _polygon_layer(name, rows, tolerance_m, sources=(NLSC,)):
    """A polygon layer from [(polygons, id, {tag: name}, {column: value})]: `name` the English
    name where there is one, `name_<tag>` per language."""
    feats = features([(polys, fid) for polys, fid, _, _ in rows], tolerance_m)
    tags = sorted({t for _, _, n, _ in rows for t in n})
    columns = {
        "id": [fid for _, fid, _, _ in rows],
        "name": [n.get("en") or next((v for v in n.values() if v), fid) for _, fid, n, _ in rows],
    }
    for t in tags:
        columns[a2.tag_field(t)] = [n.get(t, "") for _, _, n, _ in rows]
    extra = sorted({k for _, _, _, e in rows for k in e})
    for k in extra:
        columns[k] = [e.get(k, "") for _, _, _, e in rows]
    return LayerData(name, "polygon", columns, tuple(sources), features=feats)


# --- Natural Earth's admin 1 (Hong Kong, mainland China) ------------------------------------------------


def _ne_admin1(cache_dir, iso_a2):
    """The world pack's admin1 units of one country, as packbuild.sources.naturalearth reads them
    (the same ids and outlines), with Natural Earth's own properties per feature."""
    archive = fetch(url("naturalearth", "admin1"), Path(cache_dir) / "naturalearth", source="naturalearth")
    shp = unzip(archive) / f"{Path(archive).stem}.shp"
    from .world import admin1_english

    layer = naturalearth.admin1(shp, admin1_english())
    from placewise.io import read_shapefile

    props = [f.properties for f in read_shapefile(shp)]
    keep = [i for i, c in enumerate(layer.columns["country"]) if c == iso_a2]
    return layer, props, keep


def hkg(cache_dir):
    layer, _, keep = _ne_admin1(cache_dir, "HK")
    curated = json.loads(datasets.path("names", "hkg.json").read_text(encoding="utf-8"))["districts"]
    ids = [layer.columns["id"][i] for i in keep]
    if missing := sorted(set(ids) ^ set(curated)):
        raise ValueError(f"datasets/names/hkg.json and Natural Earth's Hong Kong units differ: {missing}")
    columns = {
        "id": ids,
        "name": [layer.columns["name"][i] for i in keep],
        a2.tag_field(HK): [curated[x][HK] for x in ids],
        "country": ["HK"] * len(keep),
    }
    out = LayerData("districts", "polygon", columns, (naturalearth.SOURCE, "placewise-names"),
                    features=[layer.features[i] for i in keep])  # fmt: skip
    specs = [LayerNames("districts", "admin1", aliases=(a2.tag_field(HK),), rank=ADMIN1_RANK)]
    return [out], specs, {"covers": ["HK"]}


def chn(cache_dir, inputs):
    layer, props, keep = _ne_admin1(cache_dir, "CN")
    columns = {
        "id": [layer.columns["id"][i] for i in keep],
        "name": [layer.columns["name"][i] for i in keep],
        a2.tag_field(CN): [str(props[i].get("name_zh") or "") for i in keep],
        "country": ["CN"] * len(keep),
        "type": [layer.columns["type_en"][i].lower() for i in keep],
    }
    provinces = LayerData("provinces", "polygon", columns, (naturalearth.SOURCE,),
                          features=[layer.features[i] for i in keep])  # fmt: skip
    layers = [provinces]
    specs = [LayerNames("provinces", "admin1", aliases=(a2.tag_field(CN),), rank=ADMIN1_RANK)]
    if inputs.blocked:
        codab, _ = read.codab_membership(cache_dir)
        got = read.codab(["CHN"], cache_dir, {a: c for a, (c, _) in codab.items()})["CHN"]
        if got.cls != cand.BLOCKED:
            raise ValueError(f"COD-AB CHN is {got.cls}, not {cand.BLOCKED}: check the lockfile's block")
        for rec in got.inputs:  # only CHN from the global file: the record and release check say so
            if rec.get("parts"):
                lockfile.narrow(rec["source"], rec["file"], rec["parts"])
        for u in got.units:  # COD-AB's CHN names are Simplified Chinese and English
            u.names = {(CN if t == "zh" else t): v for t, v in u.names.items()}
        layers.append(a2.layer_data([got], tolerance_m=TOLERANCE_M))
        specs.append(a2.name_spec(layers[-1]))
        log.info("chn: %d prefecture-level units from COD-AB CHN (blocked)", len(got.units))
    return layers, specs, {"covers": ["CN"]}


def osm_sa(alpha3, study_dir, levels=(2,)):
    """The `-sa` pack of a China-family country from its OpenStreetMap study pack: `admin<level>`
    layers. Share-alike: never in the attribution-only packs."""
    found = read.osm_countries(study_dir)
    if alpha3 not in found:
        raise FileNotFoundError(f"no {alpha3.lower()}-sa study pack in {study_dir}")
    layers, specs = [], []
    for level in levels:
        c = read.osm(alpha3, found[alpha3], level)
        layer = a2.layer_data([c], name=f"admin{level}", tolerance_m=TOLERANCE_M)
        layers.append(layer)
        specs.append(a2.name_spec(layer))
        log.info("%s-sa: admin %d, %d units from OpenStreetMap", alpha3.lower(), level, len(c.units))
    return layers, specs, {"covers": [read.alpha2(alpha3)]}


def write(out, name, version, built):
    layers, specs, about = built
    names = build_names(layers, specs)
    from .layer import write_pack

    path = write_pack(out, name, version, layers, created=CREATED, names=names, about={**ABOUT, **about})
    log.info("wrote %s", path)
    return path


PACKS = ("twn", "hkg", "chn", "mac")


def _unit(pack_dir, size):
    """The planner's measured unit for a built pack (packbuild.planner, measurements format)."""
    manifest = json.loads((Path(pack_dir) / "pack.json").read_text(encoding="utf-8"))
    from placewise.packs import open_pack

    pack = open_pack(pack_dir)
    return {
        "id": manifest["name"],
        "kind": "country",
        "family": "",
        "region": manifest["covers"][0],
        "bytes": size,
        "installed_bytes": sum(f["size"] for f in manifest["files"].values()),
        "features": sum(layer.count for layer in pack),
        "fallback": ["world"],
        "sources": manifest["sources"],
        "share_alike": manifest["name"].endswith("-sa"),
        "provenance": "measured",
        "notes": "#24: built by packbuild.china",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.china", description=__doc__.split("\n\n")[0])
    parser.add_argument("packs", nargs="*", default=list(PACKS), choices=PACKS)
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument(
        "--pw", action="store_true", help="also convert each pack to <out>/pw/<name>-<version>.pw"
    )
    parser.add_argument(
        "--with-blocked",
        action="store_true",
        help="chn: add COD-AB CHN's prefectures (publish-blocked; local measurement only)",
    )
    osm_help = "also chn-sa and mac-sa from packbuild.osm's study packs (share-alike)"
    parser.add_argument("--with-osm", type=Path, metavar="STUDY_DIR", help=osm_help)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    started = time.monotonic()
    inputs = read.Inputs(blocked=args.with_blocked, osm=args.with_osm)
    built = []
    for name in args.packs:
        lockfile.reset()  # each pack's inputs record: what its own build read
        if name == "twn":
            built.append(write(args.out, "twn", args.version, twn(args.cache_dir)))
        elif name == "hkg":
            built.append(write(args.out, "hkg", args.version, hkg(args.cache_dir)))
        elif name == "chn":
            built.append(write(args.out, "chn", args.version, chn(args.cache_dir, inputs)))
        elif name == "mac":
            log.info("mac: no attribution-only source has Macao's parishes (placewise-data "
                     "research/china-family.md); it waits for the OpenStreetMap -sa decision")  # fmt: skip
        if args.with_osm is not None and name in ("chn", "mac"):
            lockfile.reset()
            levels = (2, 3) if name == "chn" else (2,)
            built.append(
                write(args.out, f"{name}-sa", args.version, osm_sa(name.upper(), args.with_osm, levels))
            )
    if args.pw:
        units = []
        for path in built:
            _, size = a2.convert(path, args.out / "pw")
            units.append(_unit(path, size))
        found = args.out / "measurements-china.json"
        found.write_text(json.dumps(units, indent=1) + "\n", encoding="utf-8")
        log.info("wrote %s", found)
    log.info("done (%.0f s)", time.monotonic() - started)
    return 0


if __name__ == "__main__":
    sys.exit(main())
