"""A country extract cut down to administrative areas and places (pyosmium).

1. `cut`: keep the relations tagged boundary=administrative with an admin_level of LEVELS and the
   nodes tagged place=* (PLACES), plus every way and node those relations use (pyosmium's
   BackReferenceWriter, as `osmium tags-filter` does). The cut is a derived file in the cache,
   never in the archive; the archived extract stays as downloaded.
2. `read`: assemble each relation into a multipolygon (libosmium's area assembler, which takes
   type=boundary relations as it takes multipolygons), and read the places.

A relation the extract cuts through (a unit straddling the extract's edge) has missing ways and
does not assemble; libosmium skips it. Inside the country every unit is whole.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import gpkg

log = logging.getLogger(__name__)

LEVELS = (4, 5, 6, 7, 8, 9)  # admin_level kept: admin 1 down to the village level of most countries
PLACES = ("city", "town", "village", "hamlet", "suburb", "quarter", "neighbourhood")
SETTLEMENTS = ("city", "town", "village", "hamlet")  # places a person lives "in" (coverage: locality)


@dataclass
class Area:
    """One administrative unit: its relation id, admin_level, tags kept, and polygons, each a list
    of (n, 2) (lon, lat) rings, shell first."""

    osm_id: int
    level: int
    tags: dict
    polygons: list = field(repr=False)


@dataclass
class Place:
    osm_id: int
    place: str
    lat: float
    lon: float
    tags: dict


KEPT = ("ISO3166-2", "wikidata", "population", "ref", "claimed_by", "disputed_by")


def kept_tags(tags):
    """The tags the study keeps: name, every name:<lang>, the codes and counts it reports, and
    whose claim a unit is (`claimed_by`, `disputed_by`: packbuild.osm.sa leaves out units claimed by
    another country than the one the world pack places them in)."""
    out = {}
    for t in tags:
        k = t.k
        if k == "name" or k.startswith("name:") or k in KEPT:
            out[k] = t.v
    return out


def _admin_level(tags):
    try:
        return int(tags.get("admin_level", ""))
    except ValueError:
        return None


def cut(src, dst):
    """Write `dst`: the administrative relations and places of `src`, reference-complete. Returns
    dst."""
    import osmium

    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name("part-" + dst.name)
    wanted = osmium.filter.TagFilter(("boundary", "administrative"), *(("place", p) for p in PLACES))
    entities = osmium.osm.NODE | osmium.osm.RELATION
    n = {"relations": 0, "places": 0}
    with osmium.BackReferenceWriter(str(tmp), ref_src=str(src), overwrite=True) as writer:
        for obj in osmium.FileProcessor(str(src), entities).with_filter(wanted):
            if obj.is_relation():
                if obj.tags.get("boundary") != "administrative" or _admin_level(obj.tags) not in LEVELS:
                    continue
                n["relations"] += 1
            elif obj.tags.get("place") in PLACES:
                n["places"] += 1
            else:
                continue
            writer.add(obj)
    tmp.replace(dst)
    log.info("%s: %d relations, %d places -> %s", Path(src).name, n["relations"], n["places"], dst.name)
    return dst


def read(path):
    """([Area], [Place]) of a cut file."""
    import osmium

    wkb = osmium.geom.WKBFactory()
    areas, places = [], []
    admin = osmium.filter.TagFilter(("boundary", "administrative"))
    for obj in osmium.FileProcessor(str(path)).with_areas(admin):
        if obj.is_node():
            place = obj.tags.get("place")
            if place in PLACES and obj.location.valid():
                places.append(Place(obj.id, place, obj.location.lat, obj.location.lon, kept_tags(obj.tags)))
        elif obj.is_area() and not obj.from_way():
            level = _admin_level(obj.tags)
            if obj.tags.get("boundary") != "administrative" or level not in LEVELS:
                continue
            try:
                blob = bytes.fromhex(wkb.create_multipolygon(obj))
            except RuntimeError:  # an invalid area libosmium could not make polygons of
                continue
            polys, _ = gpkg._wkb(memoryview(blob), 0)
            if polys:
                areas.append(Area(obj.orig_id(), level, kept_tags(obj.tags), polys))
    log.info("%s: %d areas, %d places", Path(path).name, len(areas), len(places))
    return areas, places


def representative_point(polygons):
    """(lon, lat) of a point inside the largest polygon: the middle of the widest inside stretch of
    the horizontal line through its bounding box's middle (even-odd over its rings)."""
    shell_area = [abs(_shoelace(p[0])) for p in polygons]
    rings = polygons[int(np.argmax(shell_area))]
    lo = min(r[:, 1].min() for r in rings)
    hi = max(r[:, 1].max() for r in rings)
    y = (lo + hi) / 2
    xs = []
    for r in rings:
        a, b = r[:-1], r[1:]
        cross = (a[:, 1] > y) != (b[:, 1] > y)
        a, b = a[cross], b[cross]
        xs.append(a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1]))
    xs = np.sort(np.concatenate(xs)) if xs else np.zeros(0)
    if len(xs) < 2:
        r = rings[0]
        return float(r[:, 0].mean()), float(r[:, 1].mean())
    starts, ends = xs[0::2][: len(xs) // 2], xs[1::2][: len(xs) // 2]
    i = int(np.argmax(ends - starts))
    return float((starts[i] + ends[i]) / 2), float(y)


def _shoelace(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
