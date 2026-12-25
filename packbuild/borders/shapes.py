"""Pack polygons as shapely geometries (x = longitude, y = latitude) and back."""

import numpy as np
import shapely

from placewise.model import Feature, Outline

from .rules import GRID


def polygons(g):
    """The Polygons of any geometry, empty ones left out."""
    found = [g]
    while any(hasattr(p, "geoms") for p in found):
        found = [q for p in found for q in (p.geoms if hasattr(p, "geoms") else (p,))]
    return [p for p in found if p.geom_type == "Polygon" and not p.is_empty]


def areal(g):
    """`g` without the points and lines an overlay leaves where outlines touch."""
    if g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    return shapely.MultiPolygon(polygons(g))


def union(geoms):
    return areal(shapely.union_all(list(geoms), grid_size=GRID))


def from_arrays(lat, lon, ring, part, feature):
    """One MultiPolygon per feature from a layer's geometry arrays (degrees, and the offsets of
    docs/pack-format.md), as stored: nothing is repaired."""
    xy = np.column_stack([lon, lat])
    out = []
    for f in range(len(feature) - 1):
        parts = []
        for p in range(feature[f], feature[f + 1]):
            rings = [xy[ring[r] : ring[r + 1]] for r in range(part[p], part[p + 1])]
            rings = [r for r in rings if len(r) >= 3]
            if rings:
                parts.append(shapely.Polygon(rings[0], rings[1:]))
        out.append(shapely.MultiPolygon(parts))
    return out


def from_layer(layer):
    """from_arrays of a polygon layer of an opened pack."""
    a = {k: np.asarray(layer._array(f"geom/{k}")) for k in ("lat", "lon", "ring", "part", "feature")}
    return from_arrays(a["lat"] / 1e7, a["lon"] / 1e7, a["ring"], a["part"], a["feature"])


def from_features(features):
    """One MultiPolygon per placewise Feature, on the packs' grid."""
    out = []
    for f in features:
        parts = []
        for o in f.outlines:
            rings = [np.round(np.asarray(r, dtype=np.float64)[:, ::-1], 7) for r in o.rings]
            parts.append(shapely.Polygon(rings[0], rings[1:]))
        out.append(shapely.MultiPolygon(parts))
    return out


def to_feature(g, feature):
    """`feature` with the outlines of `g`."""
    outlines = []
    for p in polygons(g):
        rings = [np.asarray(r.coords)[:-1, ::-1] for r in (p.exterior, *p.interiors)]
        outlines.append(Outline(tuple(tuple(map(tuple, r.tolist())) for r in rings)))
    return Feature(tuple(outlines), feature.properties, feature.id)


def sound(geoms):
    """`geoms`, those that are not valid repaired."""
    geoms = np.asarray(geoms, dtype=object)
    bad = ~shapely.is_valid(geoms)
    if bad.any():
        geoms = geoms.copy()
        geoms[bad] = shapely.make_valid(geoms[bad])
    return geoms
