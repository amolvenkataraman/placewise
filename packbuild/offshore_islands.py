"""Taiwan's offshore counties in the world pack: Matsu (Lienchiang County) and Kinmen's islands
that Natural Earth 1:10m does not draw, taken from the `twn` pack (NLSC, MOI; OGDL-Taiwan-1.0).

Natural Earth draws no Matsu land at all, so a point on Nangan answered China (the nearest country
within territorial waters, the Fujian coast), though Taiwan administers it and decision 0004 of
placewise-data's register decides it with Kinmen (de facto Taiwan / Lienchiang; Fujian under the
views giving China). Natural Earth's Kinmen (`iso:TW-KIN`) is Greater and Lesser Kinmen only: Wuqiu
and the small islets are missing.

`add(countries, admin1, twn)` takes the county polygons of a built `twn` pack (its `counties` layer,
NLSC's county file simplified at the pack's tolerance) and

- appends the admin-1 unit `iso:TW-LIE` Lienchiang (ISO 3166-2:TW's code; CLDR `en` "Lienchiang")
  with every Lienchiang outline, its Natural Earth columns those of `iso:TW-KIN` (the same country
  in every view);
- adds to `iso:TW-KIN` the Kinmen County outlines whose box meets none of Natural Earth's Kinmen
  outlines (Natural Earth's coarse outline stays where it draws the island);
- adds every outline added to the admin-1 layer to Taiwan's countries row as well.

None of the added outlines may start inside another country's polygon (checked: a build fails
rather than give ground two countries). Nothing is subtracted: on 2026-12-15's inputs, Lienchiang
overlaps none of Natural Earth's polygons and Kinmen County overlaps only Natural Earth's Kinmen.
"""

import dataclasses
import logging
from pathlib import Path

import numpy as np

from placewise.model import Feature

log = logging.getLogger(__name__)

SOURCE = "nlsc-taiwan-boundaries"
TW = "iso:TW"
LIENCHIANG = "iso:TW-LIE"
KINMEN = "iso:TW-KIN"
# the twn pack's county ids (NLSC COUNTYCODE)
TWN_LIENCHIANG = "nlsc:09007"
TWN_KINMEN = "nlsc:09020"
LIENCHIANG_NAME = "Lienchiang"  # CLDR 49 en subdivision `twlie`; NE names Kinmen "Kinmen"


def read_twn(path):
    """{twn county id: (outline, ...)} of Lienchiang and Kinmen from a built twn pack (a `.pw` file or
    a schema-2 directory)."""
    from placewise.packs import open_pack

    layer = open_pack(Path(path))["counties"]
    ids = list(layer.column("id"))
    out = {}
    for cid in (TWN_LIENCHIANG, TWN_KINMEN):
        if cid not in ids:
            raise ValueError(f"{path}: the twn pack's counties layer has no {cid}")
        out[cid] = layer.feature(ids.index(cid)).outlines
    return out


def _box(outline):
    ring = np.asarray(outline.rings[0], dtype=np.float64)  # (lat, lon)
    return (*ring.min(axis=0), *ring.max(axis=0))  # south, west, north, east


def _meets(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _inside(outline, lat, lon):
    """Even-odd containment over the outline's rings (placewise.model.Outline's rule)."""
    hits = 0
    for ring in outline.rings:
        r = np.asarray(ring, dtype=np.float64)
        y, x = r[:, 0], r[:, 1]
        yn, xn = np.roll(y, -1), np.roll(x, -1)
        crosses = (y > lat) != (yn > lat)
        with np.errstate(divide="ignore", invalid="ignore"):
            x_cross = x + (lat - y) * (xn - x) / (yn - y)
        hits += int(np.count_nonzero(crosses & (lon < x_cross)))
    return hits % 2 == 1


def _row(layer, fid):
    ids = layer.columns["id"]
    if fid not in ids:
        raise ValueError(f"the {layer.name} layer has no {fid}")
    return list(ids).index(fid)


def _check_free(countries, outlines, own):
    """Fail if an added outline's first vertex is inside another country's polygon."""
    feats = countries.features
    boxes = [[_box(o) for o in f.outlines] for f in feats]
    for o in outlines:
        lat, lon = o.rings[0][0]
        for k, f in enumerate(feats):
            if k == own:
                continue
            for box, other in zip(boxes[k], f.outlines, strict=True):
                if _meets((lat, lon, lat, lon), box) and _inside(other, lat, lon):
                    raise ValueError(
                        f"an outline added to Taiwan at {lat:.5f},{lon:.5f} lies in {f.id}'s polygon"
                    )


def add(countries, admin1, twn):
    """(countries, admin1) with Matsu and Kinmen's undrawn islands added (module docstring). `twn`:
    read_twn()'s {county id: outlines}."""
    if LIENCHIANG in admin1.columns["id"]:
        raise ValueError(f"the admin1 layer already has {LIENCHIANG}: Natural Earth draws Matsu now")
    ci, ki = _row(countries, TW), _row(admin1, KINMEN)
    kinmen_boxes = [_box(o) for o in admin1.features[ki].outlines]
    matsu = tuple(twn[TWN_LIENCHIANG])
    kinmen = tuple(o for o in twn[TWN_KINMEN] if not any(_meets(_box(o), b) for b in kinmen_boxes))
    _check_free(countries, matsu + kinmen, ci)

    c_feats = list(countries.features)
    c_feats[ci] = Feature(c_feats[ci].outlines + matsu + kinmen, {}, c_feats[ci].id)
    countries = dataclasses.replace(
        countries,
        features=c_feats,
        sources=tuple(dict.fromkeys((*countries.sources, SOURCE))),
    )

    a_feats = list(admin1.features)
    a_feats[ki] = Feature(a_feats[ki].outlines + kinmen, {}, a_feats[ki].id)
    a_feats.append(Feature(matsu, {}, LIENCHIANG))
    own = {"id": LIENCHIANG, "name": LIENCHIANG_NAME, "code": "LIE", "name_local": "", "name_alt": ""}
    own.update(geonames="", region="", region_code="")
    columns = {name: [*values, own.get(name, values[ki])] for name, values in admin1.columns.items()}
    admin1 = dataclasses.replace(
        admin1,
        columns=columns,
        features=a_feats,
        sources=tuple(dict.fromkeys((*admin1.sources, SOURCE))),
    )
    log.info(
        "Taiwan's offshore counties from the twn pack: %d Lienchiang outlines (%s), %d Kinmen outlines",
        len(matsu),
        LIENCHIANG,
        len(kinmen),
    )
    return countries, admin1
