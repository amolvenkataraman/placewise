"""Polygon layers: which feature contains each point, and how far each point is from features'
boundaries (docs/pack-format.md).

Containment is answered by the compiled reader (placewise._core, crates/placewise-pack): the
query point is rounded to e7 as the stored vertices were, then tested with the even-odd rule over
all rings of a feature in exact integer arithmetic, so every platform gives the same answer, a
point exactly on an edge included (inside when the edge is on its west or south side: the ray to
the east counts an edge when min(lat) <= lat < max(lat) and it crosses strictly east).

Distances to features' boundaries are answered there too (crates/placewise-pack, edges.rs): each
edge a great-circle arc, measured with libm's functions so every platform gives the same bits,
the borders in trees of spherical caps that decide only which edges are measured: each feature's
built the first time a distance to it is asked, so a layer holds the vertices of only those.
"""

import numpy as np

from placewise.constants import packs as consts
from placewise.model import BBox, Feature, Outline

from ._geometry import planar as gm
from ._layer import Layer, PackFormatError, read_json
from ._lazy import once


class PolygonLayer(Layer):
    @once
    def _grid_meta(self):
        if self._core.schema3:
            return self._core.json(f"{self.name}/{consts.GRID_DIR}/{consts.GRID_META}")
        return read_json(
            self.path / consts.GRID_DIR / consts.GRID_META,
            f"{self.name}/{consts.GRID_DIR}/{consts.GRID_META}",
        )

    @property
    def cell_deg(self):
        return float(self._grid_meta["cell_deg"])

    @property
    def grid_shape(self):
        """(rows, cols) of the grid index (its cells: the world's, or the rectangle the layer reaches)."""
        return int(self._grid_meta["rows"]), int(self._grid_meta["cols"])

    @property
    def grid_inside(self):
        """Per cell, the feature that answers every point in it, or -1 (grid/inside.npy)."""
        return self._array(f"{consts.GRID_DIR}/inside.npy")

    @grid_inside.setter
    def grid_inside(self, value):
        # for tests and experiments: all -1 turns the shortcut off
        self._arrays[f"{consts.GRID_DIR}/inside.npy"] = value
        self._use_inside = bool(np.any(np.asarray(value) >= 0))

    _use_inside = True

    @once
    def _compiled(self):
        """The layer in the compiled reader (placewise._core.PolygonLayer)."""
        from placewise import _core

        try:
            return self._core.pack.polygon_layer(self.name)
        except _core.PackFormatError as err:
            raise PackFormatError(f"{self.path}: {err}") from None

    @once
    def _geom(self):
        lat = gm.from_e7(self._array(f"{consts.GEOM_DIR}/lat.npy"))
        lon = gm.from_e7(self._array(f"{consts.GEOM_DIR}/lon.npy"))
        ring = np.asarray(self._array(f"{consts.GEOM_DIR}/ring.npy"))
        part = np.asarray(self._array(f"{consts.GEOM_DIR}/part.npy"))
        feature = np.asarray(self._array(f"{consts.GEOM_DIR}/feature.npy"))
        return {"lat": lat, "lon": lon, "ring": ring, "part": part, "feature": feature}

    def rings(self):
        """(lat, lon, starts): every ring's vertices in degrees, end to end, and where each ring
        starts (one more entry at the end). Rings close implicitly."""
        g = self._geom
        return g["lat"], g["lon"], g["ring"]

    @once
    def _bbox(self):
        return gm.from_e7(self._array(f"{consts.GEOM_DIR}/bbox.npy")).reshape(-1, 4)

    def query(self, lats, lons):
        """Index of the first feature containing each point, or -1. Vectorised; keeps the input's
        shape, plain int for a scalar. Cells the grid marks as wholly inside a feature answer
        without geometry; elsewhere only the cell's candidates get the exact test."""
        lat, lon = _points(lats, lons)
        shape = lat.shape
        if self.count and lat.size:
            result = self._compiled.query(_flat(lat), _flat(lon), self._use_inside).reshape(shape)
        else:
            result = np.full(shape, -1, dtype=np.int64)
        return int(result) if result.ndim == 0 else result

    def contains(self, lats, lons, features):
        """Whether each point lies inside the feature given for it (an index per point; -1 is in
        none), whichever feature `query` would name first. Vectorised, the same exact test as
        `query`; keeps the input's shape, plain bool for a scalar."""
        lat, lon, feature = np.broadcast_arrays(
            np.asarray(lats, dtype=np.float64), np.asarray(lons, dtype=np.float64), np.asarray(features)
        )
        shape = lat.shape
        feature = feature.ravel().astype(np.int64)
        if len(feature) and (feature.max() >= self.count or feature.min() < -1):
            raise IndexError(f"feature index out of range for a layer of {self.count}")
        if self.count and lat.size:
            inside = self._compiled.contains(_flat(lat), _flat(lon), feature).reshape(shape)
        else:
            inside = np.zeros(shape, dtype=bool)
        return bool(inside) if inside.ndim == 0 else inside

    def query_all(self, lat, lon):
        """Indexes of every feature containing one point, ascending."""
        if not self.count:
            return []
        return self._compiled.query_all(float(lat), float(lon))

    def query_every(self, lats, lons):
        """Every feature containing each point, for layers whose features overlap (regions): flat
        arrays (point, feature), sorted by point then feature; `point` indexes the flattened query.
        Vectorised query_all: each point is tested against all of its grid cell's candidates."""
        lat, lon = _points(lats, lons)
        if not (self.count and lat.size):
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
        return self._compiled.query_every(_flat(lat), _flat(lon))

    def bbox(self, i):
        """The feature's bounding box; west > east when it crosses the antimeridian."""
        row = self._array(f"{consts.GEOM_DIR}/bbox.npy")[self._row_index(i)].tolist()
        return BBox(*(v / consts.E7 for v in row))

    def bboxes(self):
        """Every feature's bounding box at once: a read-only (count, 4) array of (south, west,
        north, east) degrees, as bbox(i) gives one at a time."""
        boxes = self._bbox.view()
        boxes.flags.writeable = False
        return boxes

    def feature(self, i):
        """Feature i with its full geometry, its row as properties and its id."""
        i = self._row_index(i)
        g = self._geom
        outlines = []
        for p in range(g["feature"][i], g["feature"][i + 1]):
            rings = []
            for r in range(g["part"][p], g["part"][p + 1]):
                vs, ve = g["ring"][r], g["ring"][r + 1]
                rings.append(tuple(zip(g["lat"][vs:ve].tolist(), g["lon"][vs:ve].tolist(), strict=True)))
            outlines.append(Outline(tuple(rings)))
        properties = self.row(i)
        return Feature(outlines=tuple(outlines), properties=properties, id=properties.get("id"))

    def nearest_edge_km(self, lat, lon, i):
        """Distance (km) from each point to feature i's boundary, outer rings and holes, inside or
        out (i: one feature, or one per point). Exact on the sphere, treating each edge as a
        great-circle arc (the containment test treats edges as straight in lat/lon; the two differ
        by metres on long edges). Edges along ±180, where antimeridian features are cut, are not
        borders and are skipped. Keeps the broadcast shape; plain float for a scalar."""
        lat, lon, feature = np.broadcast_arrays(
            np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64), np.asarray(i)
        )
        shape = lat.shape
        feature = feature.ravel().astype(np.int64)
        if len(feature) and (feature.max() >= self.count or feature.min() < -self.count):
            bad = feature[(feature >= self.count) | (feature < -self.count)][0]
            raise IndexError(f"row {bad} out of range for layer {self.name!r} with {self.count} rows")
        if lat.size:
            feature = feature % self.count
            best = self._compiled.nearest_edge_km(_flat(lat), _flat(lon), feature).reshape(shape)
        else:
            best = np.zeros(shape)
        return float(best) if best.ndim == 0 else best

    def near_boundary(self, lats, lons, radius_km):
        """Every feature whose boundary (outer rings and holes) comes within radius_km of each
        point, inside or out: flat arrays (point, feature, km), one row per pair at its nearest
        distance, sorted by point then feature; `point` indexes the flattened query. Distances
        as nearest_edge_km: exact, edges as great-circle arcs, cuts along ±180 not borders."""
        lat, lon = _points(lats, lons)
        if not (self.count and lat.size):
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64), np.zeros(0)
        return self._compiled.near_boundary(_flat(lat), _flat(lon), float(radius_km))

    def nearest_boundary(self, lats, lons, max_km=None):
        """(feature, km, lat, lon) per point: the feature whose boundary is nearest, how far, and
        the nearest point of that boundary; ties to the lower feature; -1, inf, NaN, NaN where no
        boundary is within max_km. Distances as nearest_edge_km. Keeps the input's shape; plain
        Python numbers for a scalar."""
        lat, lon = _points(lats, lons)
        shape = lat.shape
        if self.count and lat.size:
            limit = None if max_km is None else float(max_km)
            out = self._compiled.nearest_boundary(_flat(lat), _flat(lon), limit)
        else:
            n = lat.size
            out = (np.full(n, -1, dtype=np.int64), np.full(n, np.inf), np.full(n, np.nan), np.full(n, np.nan))
        out = [a.reshape(shape) for a in out]
        if not shape:
            return int(out[0]), float(out[1]), float(out[2]), float(out[3])
        return tuple(out)


def _points(lats, lons):
    return np.broadcast_arrays(np.asarray(lats, dtype=np.float64), np.asarray(lons, dtype=np.float64))


def _flat(values):
    """A contiguous 1-D float64 copy-free view where possible, for the compiled reader."""
    return np.ascontiguousarray(values.ravel(), dtype=np.float64)
