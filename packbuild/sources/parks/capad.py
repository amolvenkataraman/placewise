"""CAPAD 2024, the Collaborative Australian Protected Areas Database (DCCEEW, protected areas at 30
June 2024, CC BY 4.0), from the Australian Open Spatial Data copy on source.coop: one GeoParquet per
state with CAPAD's own columns, in GDA2020 longitude and latitude (used as WGS84: under 2 m apart).

Not in the source registry yet, so `fetch` has no URLs: the CC BY 4.0 is the copy's own statement, and
data.gov.au gives the 2024 edition's licence as "Not Specified". Settle that first.

Kept: areas a government runs, alone or jointly with the traditional owners (GOVERNANCE G, J), of a
type tiers.CAPAD_TYPES ranks. Dropped: private covenants and refuges, Indigenous Protected Areas
(tribal land belongs to the boundary layers, not parks: tiers.py), fish and dugong areas, reference
areas and other habitat designations, small reserves (tiers.CAPAD_MIN_KM2) and unnamed ones.

CAPAD's NAME leaves the type out ("Kakadu"), so a park is called by both: "Kakadu National Park", with
"Kakadu" as its alias. A park (`capad:<PA_ID>`) is one row per CAPAD polygon; where two overlap, both
stay.
"""

import logging
from collections import defaultdict
from pathlib import Path

from packbuild import gpkg
from packbuild.fetch import fetch as download
from packbuild.polygons import oriented

from .. import SOURCES
from . import tiers
from ._common import ParkRow, feature_of

SOURCE = "capad"
FIELDS = ("PA_ID", "NAME", "TYPE", "GOVERNANCE", "STATE", "GIS_AREA")
GOVERNMENTS = ("G", "J")  # government, joint
COMMONWEALTH = "COM"  # the "state" of Commonwealth waters
TOLERANCE_DEG = 0.0002  # about 20 m
log = logging.getLogger(__name__)


class _LonLat:
    @staticmethod
    def inverse(x, y):
        return x, y


def fetch(cache_dir, refresh=False):
    """The downloaded state files, in the registry's order."""
    folder = Path(cache_dir) / "capad"
    files = SOURCES[SOURCE].downloads.values()
    return [download(u, folder, refresh=refresh, timeout=600, source=SOURCE) for u in files]


def read(path):
    """(attributes, polygons) of each CAPAD row in a file."""
    import pyarrow.parquet as pq

    for batch in pq.ParquetFile(path).iter_batches(batch_size=500, columns=[*FIELDS, "geometry"]):
        for row in batch.to_pylist():
            blob = row.pop("geometry")
            yield row, gpkg._wkb(memoryview(blob), 0)[0] if blob else []


def parks(paths):
    """ParkRows: one per kept polygon, grouped into parks by PA_ID."""
    found, dropped = defaultdict(list), 0
    for path in paths:
        for a, polygons in read(path):
            if (kept := keep(a)) is None:
                dropped += 1
                continue
            rings = oriented(polygons)
            feature = feature_of(rings, _LonLat, f"capad:{a['PA_ID']}", TOLERANCE_DEG) if rings else None
            if feature is not None:
                found[a["PA_ID"]].append((kept, a, feature))
    rows = []
    for ident, members in sorted(found.items()):
        tier, designation = min(kept for kept, _, _ in members)
        km2 = sum(a["GIS_AREA"] or 0 for _, a, _ in members) / 100
        if tier == tiers.REGIONAL and km2 < tiers.CAPAD_MIN_KM2:
            continue
        name, aliases = named(members[0][1]["NAME"], designation)
        park = f"capad:{ident}"
        rows += [ParkRow(park, name, tier, designation, f, SOURCE, aliases) for _, _, f in members]
    parks_kept = len({r.park for r in rows})
    log.info("capad: kept %d polygons in %d parks, dropped %d", len(rows), parks_kept, dropped)
    return rows


def keep(attributes):
    """(tier, designation) of a CAPAD row, or None to leave it out."""
    a = attributes
    if a["GOVERNANCE"] not in GOVERNMENTS or not tiers.place_name((a["NAME"] or "").strip()):
        return None
    if a["TYPE"] == "Marine Park" and a["STATE"] == COMMONWEALTH:  # the Great Barrier Reef
        return tiers.NATIONAL, "Marine Park"
    return tiers.CAPAD_TYPES.get(a["TYPE"])


def named(name, designation):
    """(the park's name with its type, aliases): ("Kakadu National Park", ("Kakadu",))."""
    name = " ".join(name.split())
    if tiers.CAPAD_NAMED.search(name):
        return name, ()
    return f"{name} {designation}", (name,)
