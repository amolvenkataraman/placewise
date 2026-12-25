"""The evidence: what each country publishes as its own extent.

`Official` holds, per country (ISO alpha-2), the outlines that make up its extent near its land
borders, simplified to rules.SIMPLIFY_KM, and the source id they come from:

- the units of built packs, where they come from the country's own agency: a `states` layer, else
  `admin2`, else the towns of `admin3` or `admin4`; the US states and Canada's provinces;
- else, only where asked for, COD-AB's file of the country as its source drew it
  (rules.ORIGIN_LINES), a GeoParquet file per country in a repository on Source Cooperative.

COD-AB's units in a pack are no evidence: OCHA matched their outer edge to FAO GAUL's admin 0, which
lies kilometres off in places (Balanbale, A Lưới, Mbamba Bay), so there two neighbours always "agree".

`Official.lakes` are the lakes and reservoirs of the packs (world-water): many outlines stop at the
shore, and what such a line leaves out is not the neighbour's.
"""

import logging
from pathlib import Path

import numpy as np
import shapely

from placewise.constants.countries.countries import BY_ALPHA3

from ..admin2 import candidates
from . import rules
from .shapes import from_layer, polygons, sound

log = logging.getLogger(__name__)
COD_AB = "ocha-cod-ab"
ORIGIN = "origin_admin0"  # the registry's download: a URL with {iso3}
# layers whose rows are one country's, by (pack, layer); an `admin2` layer has a `country` column
OWN_COUNTRY = {("usa", "states"): "US", ("can", "provinces"): "CA"}
UNITS = ("states", "admin2", "admin3", "admin4")  # the first of them a country has gives its line
LAKES = ("lakes", "reservoirs")
MATCHED = frozenset((COD_AB, "ocha-cod-ab-sa"))


class Official:
    """{alpha-2: array of polygons} (`extents`) and {alpha-2: source id} (`sources`);
    `lakes`: array of polygons."""

    def __init__(self, lakes=()):
        self.extents, self.sources = {}, {}
        self.lakes = np.asarray(lakes, dtype=object)

    def add(self, country, geoms, source):
        if country in rules.NO_LINE or country in self.extents:
            return
        geoms = shapely.simplify(np.asarray(geoms, dtype=object), rules.SIMPLIFY_KM * rules.KM,
                                 preserve_topology=False)  # fmt: skip
        parts = [p for g in geoms for p in polygons(g)]
        if not parts:
            return
        self.extents[country] = sound(np.asarray(parts, dtype=object))
        self.sources[country] = source


def read(origin_dir=None, packs=()):
    """Official from `packs`, built packs (a `.pw` file or a schema-2 directory; those without a layer it
    knows are ignored), and for the countries they don't have from COD-AB's country files in
    `origin_dir` (None: none). One of the packs must hold the lakes, or half the Great Lakes change hands."""
    lakes = []
    units = {}  # country -> {layer: ([outline, ...], {source: units})}; one may be in two packs
    for path in sorted(map(Path, packs), key=lambda p: p.name):
        _units(path, units, lakes)
    if not lakes:
        raise ValueError("no pack with a `lakes` layer among the border packs: add world-water")
    out = Official(sound(np.asarray(lakes, dtype=object)))
    for country, layers in sorted(units.items()):
        geoms, sources = layers[min(layers, key=UNITS.index)]
        out.add(country, geoms, max(sorted(sources), key=sources.get))
    national = len(out.extents)
    if origin_dir is not None:
        for iso3 in rules.ORIGIN_LINES:
            path = Path(origin_dir) / f"{iso3.lower()}_admin0.parquet"
            out.add(BY_ALPHA3[iso3].alpha2, _parquet(path), COD_AB)
    log.info(
        "official lines: %d countries, %d of them COD-AB's", len(out.extents), len(out.extents) - national
    )
    return out


def fetch_origins(cache_dir):
    """The folder with every country file of rules.ORIGIN_LINES, fetched as any build input is."""
    from ..fetch import fetch
    from ..sources import url

    folder = Path(cache_dir) / COD_AB
    for iso3 in rules.ORIGIN_LINES:
        fetch(url(COD_AB, ORIGIN).format(iso3=iso3.lower()), folder, source=COD_AB)
    return folder


def caveats(sources):
    """{source id: caveat} a pack whose borders follow `sources` carries in its manifest."""
    return {k: v for s in sources for k, v in candidates.caveats(s, rules.ORIGIN_LINES).items()}


def _parquet(path):
    import pyarrow.parquet as pq

    return shapely.from_wkb(pq.read_table(path, columns=["geometry"])["geometry"].to_pylist())


def _units(path, units, lakes):
    from placewise.packs import open_pack

    pack = open_pack(path)
    for layer in pack:
        if layer.name in LAKES:
            lakes += [p for g in from_layer(layer) for p in polygons(g)]
            continue
        one = OWN_COUNTRY.get((pack.name, layer.name))
        if one is None and (layer.name not in UNITS or "country" not in layer.fields):
            continue
        n = len(layer.column("id"))
        countries = [one] * n if one else list(layer.column("country"))
        sources = list(layer.column("source")) if "source" in layer.fields else [""] * n
        sources = [s or layer.sources[0] for s in sources]
        if MATCHED.issuperset(sources):
            continue
        for country, source, geom in zip(countries, sources, from_layer(layer), strict=True):
            if source not in MATCHED:
                geoms, seen = units.setdefault(country, {}).setdefault(
                    "states" if one else layer.name, ([], {})
                )
                geoms.append(geom)
                seen[source] = seen.get(source, 0) + 1
