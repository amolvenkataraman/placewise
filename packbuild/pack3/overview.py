"""Overview geometry for schema-3 polygon layers (docs/pack-format.md, "Overview geometry").

Per band, every layer given is simplified with the others, shared borders once
(`topology.simplify`), in Web Mercator metres to the band's tolerance (one 512-px tile pixel at the
band's last zoom, at the equator). Then:

- a ring of fewer than three distinct vertices, or of less than one square pixel, is dropped;
- an arc with an edge crossing another edge of its layer is simplified again at half the
  tolerance; an edge that still crosses gets its original vertices back (the spec's "kept
  unsimplified", for the edge rather than the whole arc: one arc can be a whole coastline);
- a feature with no ring left is dropped from the band (an empty run): it is never kept at full
  detail to stand in for one that vanished.

The sections are `<layer>/overview/<b>/{feature,part,ring,lat,lon}`, row-aligned with the layer,
and the layer's manifest entry lists the bands written: `"overview": [{"zmax": 1,
"tolerance_m": 39136}, ...]`. Band 2 is written only when it is under half the size of the full
geometry.
"""

import math

import numpy as np

from . import topology

EARTH_RADIUS_M = 6_378_137.0
TILE_PX = 512
# (last zoom, tolerance in metres): one 512-px tile pixel at that zoom, at the equator
BANDS = tuple((z, round(2 * math.pi * EARTH_RADIUS_M / (TILE_PX * 2**z))) for z in (1, 3, 5))
MAX_LAT = 85.051129
RETRIES = 2  # checks after the first simplification: at half the tolerance, then none


def mercator(lat_e7, lon_e7):
    """Web Mercator metres (x, y) of e7 points, latitudes clamped to the projection's range."""
    lat = np.clip(np.asarray(lat_e7, dtype=np.float64) / 1e7, -MAX_LAT, MAX_LAT)
    lon = np.asarray(lon_e7, dtype=np.float64) / 1e7
    x = np.radians(lon) * EARTH_RADIUS_M
    y = np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)) * EARTH_RADIUS_M
    return x, y


def _area(x, y):
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))


def _survives(v, vlat, vlon, min_area):
    """Whether a simplified ring stays in its band: three distinct vertices and a square pixel."""
    if len(v) < 3 or len(np.unique(v)) < 3:
        return False
    x, y = mercator(vlat[v], vlon[v])
    return _area(x, y) >= min_area


def _segments(rings, vlat, vlon):
    """Every edge of the rings as (x0, y0, x1, y1) in Mercator, and its ends' vertex ids."""
    seg, ends = [], []
    for r in rings:
        if len(r) >= 2:
            x, y = mercator(vlat[r], vlon[r])
            seg.append(np.column_stack([x, y, np.roll(x, -1), np.roll(y, -1)]))
            ends.append(np.column_stack([r, np.roll(r, -1)]))
    if not seg:
        return np.zeros((0, 4)), np.zeros((0, 2), dtype=np.int64)
    return np.concatenate(seg), np.concatenate(ends)


def _orient(ax, ay, bx, by, cx, cy):
    return np.sign((bx - ax) * (cy - ay) - (by - ay) * (cx - ax))


def crossing_edges(rings, vlat, vlon, cell_m=200_000.0):
    """The edges ({(a, b)} vertex ids, a < b) that properly cross another edge of the rings (of
    their own ring or another): edges that meet only at a shared vertex don't count. Edges are
    bucketed on a grid of `cell_m` metres."""
    seg, ends = _segments(rings, vlat, vlon)
    if not len(seg):
        return set()
    x0, y0, x1, y1 = seg.T
    gx0 = np.floor(np.minimum(x0, x1) / cell_m).astype(np.int64)
    gx1 = np.floor(np.maximum(x0, x1) / cell_m).astype(np.int64)
    gy0 = np.floor(np.minimum(y0, y1) / cell_m).astype(np.int64)
    gy1 = np.floor(np.maximum(y0, y1) / cell_m).astype(np.int64)
    span = (gx1 - gx0 + 1) * (gy1 - gy0 + 1)
    cells_of = {}
    for i in np.flatnonzero(span <= 64).tolist():
        for cx in range(gx0[i], gx1[i] + 1):
            for cy in range(gy0[i], gy1[i] + 1):
                cells_of.setdefault((cx, cy), []).append(i)
    bad = set()
    for members in cells_of.values():
        if len(members) < 2:
            continue
        m = np.asarray(members)
        a, b = np.triu_indices(len(m), 1)
        i, j = m[a], m[b]
        # pairs sharing an end point meet there by design
        share = (
            ((seg[i, 0] == seg[j, 0]) & (seg[i, 1] == seg[j, 1]))
            | ((seg[i, 0] == seg[j, 2]) & (seg[i, 1] == seg[j, 3]))
            | ((seg[i, 2] == seg[j, 0]) & (seg[i, 3] == seg[j, 1]))
            | ((seg[i, 2] == seg[j, 2]) & (seg[i, 3] == seg[j, 3]))
        )
        i, j = i[~share], j[~share]
        if not len(i):
            continue
        d1 = _orient(seg[i, 0], seg[i, 1], seg[i, 2], seg[i, 3], seg[j, 0], seg[j, 1])
        d2 = _orient(seg[i, 0], seg[i, 1], seg[i, 2], seg[i, 3], seg[j, 2], seg[j, 3])
        d3 = _orient(seg[j, 0], seg[j, 1], seg[j, 2], seg[j, 3], seg[i, 0], seg[i, 1])
        d4 = _orient(seg[j, 0], seg[j, 1], seg[j, 2], seg[j, 3], seg[i, 2], seg[i, 3])
        hit = (d1 * d2 < 0) & (d3 * d4 < 0)
        for e in np.concatenate([ends[i[hit]], ends[j[hit]]]).tolist():
            bad.add((min(e), max(e)))
    return bad


def band(layers, tolerance_m):
    """One band of `layers` ({name: (lat, lon, ring, part, feature)} in their final row order):
    {name: (feature, part, ring, lat, lon)} arrays, row-aligned with each layer."""
    names = list(layers)
    arcs = topology.Arcs([topology.Rings(*layers[n][:3]) for n in names])
    vlat, vlon = arcs.lat, arcs.lon
    kept = arcs.simplify(tolerance_m, mercator)
    out = arcs.rings(kept)
    # an arc with an edge crossing another edge of its layer is simplified again at half the
    # tolerance; an edge that still crosses gets its original vertices back (layers digitised from
    # different sources cross each other anyway: only crossings within a layer count)
    min_area = tolerance_m * tolerance_m
    finer, restore = {}, {}
    for attempt in range(RETRIES + 1):
        bad = set()
        for rings in out:
            bad |= crossing_edges([v for v in rings if _survives(v, vlat, vlon, min_area)], vlat, vlon)
        if not bad or attempt == RETRIES:
            break
        for idx, edges in arcs.arcs_with_edges(kept, bad).items():
            if attempt == 0:
                finer[idx] = tolerance_m / 2
            else:
                restore.setdefault(idx, set()).update(edges)
        kept = arcs.simplify(tolerance_m, mercator, finer, restore)
        out = arcs.rings(kept)
    result = {}
    for name, rings in zip(names, out, strict=True):
        part, feature = layers[name][3:]
        f_out, p_out, r_out, lat_out, lon_out = [0], [0], [0], [], []
        for f in range(len(feature) - 1):
            for p in range(feature[f], feature[f + 1]):
                kept = 0
                for r in range(part[p], part[p + 1]):
                    v = rings[r]
                    if not _survives(v, vlat, vlon, min_area):
                        continue
                    lat_out.append(vlat[v])
                    lon_out.append(vlon[v])
                    r_out.append(r_out[-1] + len(v))
                    kept += 1
                if kept:
                    p_out.append(len(r_out) - 1)
            f_out.append(len(p_out) - 1)
        cat = (lambda a: np.concatenate(a)) if lat_out else (lambda a: np.zeros(0))
        result[name] = (
            np.asarray(f_out, dtype="<i8"),
            np.asarray(p_out, dtype="<i8"),
            np.asarray(r_out, dtype="<i8"),
            cat(lat_out).astype("<i4"),
            cat(lon_out).astype("<i4"),
        )
    return result


def permute(arrays, perm):
    """A band's (feature, part, ring, lat, lon) with its rows in `perm` order (row r of the result
    is row perm[r] of `arrays`), as the converter reorders `geom/`."""
    feature, part, ring, lat, lon = (np.asarray(a) for a in arrays)
    parts = _gather(feature[:-1][perm], feature[1:][perm])
    rings = _gather(part[:-1][parts], part[1:][parts])
    verts = _gather(ring[:-1][rings], ring[1:][rings])
    return (
        _offsets((feature[1:] - feature[:-1])[perm]),
        _offsets((part[1:] - part[:-1])[parts]),
        _offsets((ring[1:] - ring[:-1])[rings]),
        lat[verts].astype("<i4"),
        lon[verts].astype("<i4"),
    )


def _gather(starts, ends):
    lens = ends - starts
    if not len(lens) or not lens.sum():
        return np.zeros(0, dtype=np.int64)
    offs = np.cumsum(lens) - lens
    return np.repeat(starts - offs, lens) + np.arange(lens.sum())


def _offsets(lens):
    return np.concatenate([[0], np.cumsum(lens)]).astype("<i8")


def add(manifest, sections, layers, perms=None, bands=None):
    """Add overview bands to `sections` and the manifest entries of `layers` ({name: (lat, lon,
    ring, part, feature)}, the full geometry in source row order; `perms[name]` is the order the
    pack's rows take, identity by default). `bands` caps how many bands are written. Returns
    {band: bytes of its coordinates}."""
    full = sum(v[0].nbytes + v[1].nbytes for v in layers.values())
    sizes = {}
    for b, (zmax, tol) in enumerate(BANDS[:bands]):  # None: all
        made = band(layers, tol)
        coords = sum(v[3].nbytes + v[4].nbytes for v in made.values())
        if b == 2 and coords * 2 >= full:
            break
        sizes[b] = coords
        for name, arrays in made.items():
            if perms is not None and name in perms:
                arrays = permute(arrays, perms[name])
            for key, a in zip(("feature", "part", "ring", "lat", "lon"), arrays, strict=True):
                sections[f"{name}/overview/{b}/{key}"] = a
            manifest["layers"][name].setdefault("overview", []).append({"zmax": zmax, "tolerance_m": tol})
    return sizes
