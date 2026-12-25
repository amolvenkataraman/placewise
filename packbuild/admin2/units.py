"""Each country's admin 2 units from its chosen source (placewise#25), read from the archive.

A country's source is packbuild.admin2.candidates' choice among the classes a build switches on
(`Inputs`): the attribution-only ones are always on (COD-AB's FAO contributions for CHN, CUB, MAR
and TJK among them since the maintainer's sign-off of 2026-12-16, `candidates.SIGNED_OFF`), and
OpenStreetMap (`osm`, share-alike, from packbuild.osm's study packs) only when a build asks
(share-alike data goes only in `-sa` packs). COD-AB's FAO contributions nobody signed off (GHA,
JPN, UZB: `candidates.BLOCKED`) are never chosen; each of them has another source.

A unit is (id, names by BCP-47 tag, polygons, country, type). Ids are the source's own code under
a prefix per source, so they stay put while the source does:

| Source | Id |
|---|---|
| OCHA COD-AB global admin 2 | `codab:<adm2_pcode>` (`codab:KE001001`) |
| geoBoundaries (gbOpen, IGO, public domain) | `gb:<ISO3>:<shapeID>` |
| MLIT N03 (Japan) | `n03:<code>`, a designated city's wards joined (`n03:13-...` by prefecture and name) |
| BKG VG250 Kreise (Germany) | `vg250:<ARS>` |
| IGN ADMIN EXPRESS départements (France) | `insee:dep:<code>` |
| ONS local authority districts (UK) | `ons:<LAD25CD>` |
| ABS local government areas (Australia) | `abs:lga:<LGA_CODE25>` |
| OpenStreetMap (`-sa` only) | `osm:<relation id>` as the study pack has it |
"""

import csv
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from placewise.constants.countries.countries import BY_ALPHA3

from .. import lockfile
from ..clean_names import real
from ..osm import attr
from . import candidates as cand
from . import study

log = logging.getLogger(__name__)
OSM = "osm"  # the share-alike class: packbuild.osm's `<alpha3>-sa` study packs


@dataclass(frozen=True)
class Inputs:
    """Which source classes a build may use. Attribution-only classes are always on."""

    osm: Path | None = None  # a folder of packbuild.osm `<alpha3>-sa` study packs: `-sa` packs only

    def classes(self):
        out = [cand.NATIONAL, cand.CODAB, cand.GEOBOUNDARIES]
        if self.osm is not None:
            out.append(OSM)
        return tuple(out)


@dataclass
class Unit:
    id: str
    names: dict  # BCP-47 tag -> name, the source's primary name first
    polys: list  # polygons, each a list of (n, 2) (lon, lat) rings, shell first
    country: str  # ISO 3166-1 alpha-2
    type: str = ""


@dataclass
class Country:
    """A country's admin 2 as one source gives it, and the inputs it was read from."""

    alpha2: str
    alpha3: str
    cls: str
    source: str
    units: list
    inputs: list = field(default_factory=list)  # lockfile.read()-style records


def alpha2(alpha3):
    return study.alpha2(alpha3)


def codab_membership(cache_dir):
    """({alpha3: (class, upstream)} of the countries COD-AB's global admin 2 has level-2 units for,
    candidates.members of it)."""
    metadata = study.archived(study.CODAB_SOURCE, study.CODAB_METADATA, cache_dir)
    with_admin2 = study.codab_admin2(cache_dir)
    codab = {a: v for a, v in cand.codab_classes(metadata).items() if a in with_admin2}
    return codab, cand.members(codab)


def choose(alpha3, membership, inputs, osm_countries=()):
    """(class, source id) for a country under `inputs`, or (None, None)."""
    allowed = inputs.classes()
    for cls in cand.CHOICE:
        if cls in allowed and alpha3 in membership[cls]:
            return cls, membership[cls][alpha3]
    if OSM in allowed and alpha3 in osm_countries:
        return OSM, "openstreetmap"
    return None, None


def _snapshot():
    return {(r["source"], r["file"]): r for r in lockfile.read()}


def _new_inputs(before):
    """The lockfile records read since `before` (a _snapshot), or re-read, as dicts."""
    now = _snapshot()
    return [dict(r) for k, r in now.items() if k not in before or before[k] != r]


def _record(source, download, cache_dir):
    """Fetch an archived input and return (path, its inputs record)."""
    path = study.archived(source, download, cache_dir)
    rec = next(
        dict(r)
        for r in lockfile.read()
        if r["source"] == source and r["file"].rsplit("/", 1)[-1] == Path(path).name
    )
    return path, rec


def _names_first(names):
    """The names that are names (packbuild.clean_names): a unit called "n.a349" has none."""
    return {k: name for k, v in names.items() if (name := real(v))}


# --- COD-AB ---------------------------------------------------------------------------------------

CODAB_COLUMNS = (
    "adm0_pcode", "adm2_pcode", "adm2_name", "adm2_name1", "adm2_name2", "lang", "lang1", "lang2", "level",
)  # fmt: skip


def codab(alpha3s, cache_dir, cls_of, batch=12):
    """{alpha3: Country} from COD-AB's global admin 2 (level-2 units), read a few countries at a
    time; each country's inputs record names only its own part of the file."""
    path, rec = _record(study.CODAB_SOURCE, study.CODAB_ADMIN2, cache_dir)
    gdb = f"/vsizip/{path}/global_admin2.gdb"
    out = {}
    todo = sorted(alpha3s)
    for k in range(0, len(todo), batch):
        part = todo[k : k + batch]
        where = "level = 2 AND adm0_pcode IN ({})".format(", ".join(f"'{a}'" for a in part))
        v, polys = attr._ogr(gdb, "global_admin2", CODAB_COLUMNS, where=where)
        by = {a: [] for a in part}
        for i, rings in enumerate(polys):
            names = {}
            for name, lang in (("adm2_name", "lang"), ("adm2_name1", "lang1"), ("adm2_name2", "lang2")):
                if v[name][i] and v[lang][i]:
                    names.setdefault(_tag(v[lang][i]), str(v[name][i]).strip())
            a3 = str(v["adm0_pcode"][i])
            by[a3].append(Unit(f"codab:{v['adm2_pcode'][i]}", _names_first(names), rings, alpha2(a3)))
        for a3, units in by.items():
            if units:
                out[a3] = Country(alpha2(a3), a3, cls_of[a3], study.CODAB_SOURCE, units,
                                  [dict(rec, parts=[a3])])  # fmt: skip
        log.info("codab: %s (%d units)", " ".join(part), sum(len(u) for u in by.values()))
    return out


def _tag(lang):
    """COD-AB's `lang` ("en", "fr", "es-MX", "pt") as a BCP-47 tag: lower-case language, region kept."""
    head, _, rest = str(lang).strip().partition("-")
    return head.lower() + (f"-{rest.upper()}" if rest else "")


# --- national portals and geoBoundaries -----------------------------------------------------------

NATIONAL_IDS = {  # alpha3 -> (id prefix, the reader's names tag fix)
    "JPN": "n03:",
    "DEU": "vg250:",
    "FRA": "insee:dep:",
    "GBR": "ons:",
    "AUS": "abs:lga:",
}


def national(alpha3, cache_dir):
    spec = next(s for s in cand.NATIONAL_LAYERS if s.alpha3 == alpha3)
    before = _snapshot()
    path = study.archived(spec.source, spec.download, cache_dir)
    if spec.reader == "ogr":
        records, names, ids = study._ogr_layer(path, cache_dir, spec.args[0], *spec.names)
    else:
        records, names, ids = attr.READERS[spec.reader](path, cache_dir, *spec.args)
    prefix = NATIONAL_IDS[alpha3]
    units = [
        Unit(f"{prefix}{i}", _names_first(n), r, alpha2(alpha3))
        for i, n, r in zip(ids, names, records, strict=True)
        if any(len(p) and len(p[0]) >= 4 for p in r)  # ABS's "No usual address" LGAs have no polygon
    ]
    return Country(alpha2(alpha3), alpha3, cand.NATIONAL, spec.source, units, _new_inputs(before))


def geoboundaries(alpha3, cache_dir):
    spec = next(s for s in cand.GEOBOUNDARIES_LAYERS if s.alpha3 == alpha3)
    before = _snapshot()
    path = study.archived(spec.source, spec.download, cache_dir)
    records, names, ids = study._ogr_layer(path, cache_dir, spec.args[0], *spec.names)
    units = [
        Unit(f"gb:{alpha3}:{i}", _names_first(n), r, alpha2(alpha3))
        for i, n, r in zip(ids, names, records, strict=True)
    ]
    return Country(alpha2(alpha3), alpha3, cand.GEOBOUNDARIES, spec.source, units, _new_inputs(before))


# --- OpenStreetMap (share-alike) ------------------------------------------------------------------


def osm_countries(folder):
    """{alpha3: study pack path} of the `<alpha3>-sa` study packs in `folder`."""
    out = {}
    for p in sorted(Path(folder).glob("*-sa-*")):
        m = re.fullmatch(r"([a-z]{3})-sa-(\d{4}\.\d{2}(?:\.\d+)?)", p.name)
        if m and p.is_dir():
            out[m.group(1).upper()] = p
    return out


def osm(alpha3, pack_path, level=2):
    """A country's admin `level` from its OpenStreetMap study pack (packbuild.osm.levels says which
    admin_level that is). Where a country's level has stand-ins (levels.FILL: China's four
    municipalities have no prefecture level), the stand-in's units whose box no unit of the wanted
    level overlaps are added."""
    from placewise.packs import open_pack

    from ..osm import levels

    code = alpha2(alpha3)
    pack = open_pack(pack_path)
    want = levels.LEVELS[code][level]
    fills = [o for lv, o in levels.FILL.get(code, {}).items() if lv == level]
    units, boxes = [], []
    for osm_level in (want, *fills):
        name = f"level{osm_level}"
        if name not in pack:
            continue
        layer = pack[name]
        ids, nm = layer.column("id").tolist(), layer.column("name").tolist()
        en = layer.column("name_en").tolist() if "name_en" in layer.fields else [""] * layer.count
        iso = layer.column("iso").tolist() if "iso" in layer.fields else [code] * layer.count
        for r in range(layer.count):
            if iso[r] and iso[r] != code:
                continue
            b = layer.bbox(r)
            box = (b.south, b.west, b.north, b.east)
            if osm_level != want and any(_overlap(box, o) for o in boxes):
                continue
            if osm_level == want:
                boxes.append(box)
            rings = _rings(layer, r)
            units.append(Unit(str(ids[r]), _names_first({"und": nm[r], "en": en[r]}), rings, code))
    rec = {"source": "openstreetmap", "file": Path(pack_path).name, "sha256": "", "parts": [alpha3]}
    return Country(code, alpha3, OSM, "openstreetmap", units, [rec])


def _overlap(a, b, margin=0.02):
    """Whether two (south, west, north, east) boxes overlap by more than `margin` degrees."""
    return (min(a[2], b[2]) - max(a[0], b[0]) > margin) and (min(a[3], b[3]) - max(a[1], b[1]) > margin)


def _rings(layer, r):
    """A pack feature as [[(n, 2) (lon, lat) rings]]: each outline a polygon, shell first."""
    import numpy as np

    out = []
    for outline in layer.feature(r).outlines:
        out.append([np.array([(lo, la) for la, lo in ring], dtype=np.float64) for ring in outline.rings])
    return out


# --- every chosen country ---------------------------------------------------------------------------


def read(alpha3s, cache_dir, inputs, membership, codab_cls):
    """{alpha3: Country} for the countries in `alpha3s` that have a source under `inputs`."""
    osm_packs = osm_countries(inputs.osm) if inputs.osm is not None else {}
    chosen = {a: choose(a, membership, inputs, osm_packs) for a in alpha3s}
    out = {}
    for a, (cls, _) in sorted(chosen.items()):
        if cls == cand.NATIONAL:
            out[a] = national(a, cache_dir)
        elif cls == cand.GEOBOUNDARIES:
            out[a] = geoboundaries(a, cache_dir)
        elif cls == OSM:
            out[a] = osm(a, osm_packs[a])
    from_codab = [a for a, (cls, _) in chosen.items() if cls == cand.CODAB]
    out.update(codab(from_codab, cache_dir, codab_cls))
    return out


def known_countries():
    """Every ISO 3166-1 alpha-3 placewise knows."""
    return sorted(BY_ALPHA3)


def countries_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["alpha2", "alpha3", "class", "source", "units"])
        w.writerows(rows)
