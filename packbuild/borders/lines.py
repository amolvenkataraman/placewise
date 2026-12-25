"""The evidence: what each country publishes as its own extent.

`Official` holds, per country (ISO alpha-2), the outlines that make up its extent near its land
borders, simplified to rules.SIMPLIFY_KM, and the source id they come from:

- COD-AB's file of the country as its source drew it (rules.ORIGIN_LINES), a GeoParquet file per
  country, `<iso3>_admin0.parquet`, in OCHA's repository on Source Cooperative;
- else the units of the packs placewise ships: `admin2` layers, the US states, Canada's provinces.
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
# their own lines, not edges matched to a common admin 0 by OCHA
MATCHED = frozenset((COD_AB, "ocha-cod-ab-sa"))


class Official:
    """{alpha-2: array of polygons} (`extents`), {alpha-2: source id} (`sources`), and the countries
    whose line is their own (`own`), not one matched to the neighbour's."""

    def __init__(self):
        self.extents, self.sources, self.own = {}, {}, set()

    def add(self, country, geoms, source, own):
        if country in rules.NO_LINE or country in self.extents:
            return
        geoms = shapely.simplify(np.asarray(geoms, dtype=object), rules.SIMPLIFY_KM * rules.KM,
                                 preserve_topology=False)  # fmt: skip
        parts = [p for g in geoms for p in polygons(g)]
        if not parts:
            return
        self.extents[country] = sound(np.asarray(parts, dtype=object))
        self.sources[country] = source
        if own:
            self.own.add(country)


def read(origin_dir=None, packs=()):
    """Official from COD-AB's country files in `origin_dir` (None: none) and from `packs`: built packs
    (a `.pw` file or a schema-2 directory), those without a layer it knows ignored."""
    out = Official()
    if origin_dir is not None:
        for iso3 in rules.ORIGIN_LINES:
            path = Path(origin_dir) / f"{iso3.lower()}_admin0.parquet"
            out.add(BY_ALPHA3[iso3].alpha2, _parquet(path), COD_AB, own=True)
    units = {}  # country -> ([outline, ...], {source: units}); a country may be in two packs' layers
    for path in sorted(map(Path, packs), key=lambda p: p.name):
        _units(path, units)
    for country, (geoms, sources) in sorted(units.items()):
        source = max(sorted(sources), key=sources.get)
        out.add(country, geoms, source, own=source not in MATCHED)
    log.info("official lines: %d countries, %d of them their own", len(out.extents), len(out.own))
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


def _units(path, units):
    from placewise.packs import open_pack

    pack = open_pack(path)
    for layer in pack:
        one = OWN_COUNTRY.get((pack.name, layer.name))
        if one is None and layer.name != "admin2":
            continue
        n = len(layer.column("id"))
        countries = [one] * n if one else list(layer.column("country"))
        sources = list(layer.column("source")) if "source" in layer.fields else [""] * n
        sources = [s or layer.sources[0] for s in sources]
        for country, source, geom in zip(countries, sources, from_layer(layer), strict=True):
            geoms, seen = units.setdefault(country, ([], {}))
            geoms.append(geom)
            seen[source] = seen.get(source, 0) + 1
