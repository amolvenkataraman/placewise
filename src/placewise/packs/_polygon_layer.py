"""Polygon layers: which feature contains each point, and how far each point is from features'
boundaries (docs/pack-format.md).

Containment is answered by the compiled reader (placewise._core, crates/placewise-pack): the
query point is rounded to e7 as the stored vertices were, then tested with the even-odd rule over
all rings of a feature in exact integer arithmetic, so every platform gives the same answer, a
point exactly on an edge included (inside when the edge is on its west or south side: the ray to
the east counts an edge when min(lat) <= lat < max(lat) and it crosses strictly east).
"""

import numpy as np

from placewise.constants import packs as consts
from placewise.constants.earth import MEAN_RADIUS_KM
from placewise.geo import haversine, lines
from placewise.model import BBox, Feature, Outline

from ._distances.boundary import Boundary
from ._distances.edges import EdgeCaps
from ._geometry import planar as gm
from ._layer import Layer, PackFormatError, read_json
from ._lazy import once

# queries x edges handled at once by nearest_edge_km, to bound memory
_EDGE_BLOCK = 1_000_000
_EDGE_SLACK_KM = 1e-9  # so rounding in the bound never drops the nearest edge
# nearest_edge_km measures every edge (cheaper to set up) for one feature up to these query x edges
_MEASURE_ALL_PAIRS = 65_536


class PolygonLayer(Layer):
    @once
    def _grid_meta(self):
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
        nxt = gm.ring_next(ring, len(lat))
        return {
            "lat": lat,
            "lon": lon,
            "ring": ring,
            "part": part,
            "feature": feature,
            # a feature's rings are contiguous, so its edges are one slice of these arrays
            "vertex": ring[part[feature]],
            "lat_b": lat[nxt],
            "lon_b": lon[nxt],
        }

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

    def _edges(self, i):
        g = self._geom
        vs, ve = g["vertex"][i], g["vertex"][i + 1]
        return g["lat"][vs:ve], g["lon"][vs:ve], g["lat_b"][vs:ve], g["lon_b"][vs:ve]

    def bbox(self, i):
        """The feature's bounding box; west > east when it crosses the antimeridian."""
        return BBox(*self._bbox[self._row_index(i)].tolist())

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
        flat_lat, flat_lon, feature = lat.ravel(), lon.ravel(), feature.ravel().astype(np.int64)
        if len(feature) and (feature.max() >= self.count or feature.min() < -self.count):
            bad = feature[(feature >= self.count) | (feature < -self.count)][0]
            raise IndexError(f"row {bad} out of range for layer {self.name!r} with {self.count} rows")
        feature = feature % max(self.count, 1)
        best = np.full(flat_lat.shape, np.inf)
        finite = np.isfinite(flat_lat) & np.isfinite(flat_lon)
        ok = np.flatnonzero(finite & (np.abs(flat_lat) <= 90))
        single = len(ok) and (feature[ok] == feature[ok[0]]).all()
        if single and len(ok) * self._edge_count(feature[ok[0]]) <= _MEASURE_ALL_PAIRS:
            best[ok] = self._every_edge_km(flat_lat[ok], flat_lon[ok], int(feature[ok[0]]))
        elif len(ok):
            best[ok] = self._edge_caps.km(flat_lat[ok], flat_lon[ok], feature[ok])
        odd = np.flatnonzero(finite & (np.abs(flat_lat) > 90))  # no such point; answered as before
        for f in np.unique(feature[odd]).tolist():
            at = odd[feature[odd] == f]
            best[at] = self._every_edge_km(flat_lat[at], flat_lon[at], f)
        best = best.reshape(shape)
        return float(best) if best.ndim == 0 else best

    @once
    def _edge_caps(self):
        g = self._geom

        def rings(f):
            return g["ring"][g["part"][g["feature"][f]] : g["part"][g["feature"][f + 1]] + 1]

        return EdgeCaps(g["lat"], g["lon"], g["lat_b"], g["lon_b"], rings, self.count)

    def _edge_count(self, i):
        g = self._geom
        return int(g["vertex"][i + 1] - g["vertex"][i])

    def _every_edge_km(self, flat_lat, flat_lon, i):
        """nearest_edge_km measuring every edge of the feature (pruned by the nearest vertex)."""
        ya, xa, yb, xb = self._edges(i)
        real = ~((np.abs(xa) == 180) & (np.abs(xb) == 180))
        ya, xa, yb, xb = ya[real], xa[real], yb[real], xb[real]
        best = np.full(flat_lat.shape, np.inf)
        if len(ya):
            a, b = lines._unit(ya, xa), lines._unit(yb, xb)
            length = haversine(ya, xa, yb, xb)
            step = max(1, _EDGE_BLOCK // len(ya))
            for q0 in range(0, len(flat_lat), step):
                qlat, qlon = flat_lat[q0 : q0 + step, None], flat_lon[q0 : q0 + step, None]
                to_start = haversine(qlat, qlon, ya[None, :], xa[None, :])
                # the nearest vertex bounds the answer; by the triangle inequality an edge can only
                # beat it if its start is within that distance plus the edge's own length
                bound = to_start.min(axis=1, keepdims=True)
                qi, ei = np.nonzero(to_start - length[None, :] <= bound + _EDGE_SLACK_KM)
                p = lines._unit(qlat[qi, 0], qlon[qi, 0])
                angle = lines._nearest_on_arcs(p, a[ei], b[ei])[1]
                chunk = np.full(len(qlat), np.inf)
                np.minimum.at(chunk, qi, angle * MEAN_RADIUS_KM)
                best[q0 : q0 + step] = chunk
        return best

    @once
    def _boundary(self):
        g = self._geom
        owner = np.repeat(np.arange(self.count), np.diff(g["vertex"]))
        return Boundary(g["lat"], g["lon"], g["lat_b"], g["lon_b"], owner)

    def near_boundary(self, lats, lons, radius_km):
        """Every feature whose boundary (outer rings and holes) comes within radius_km of each
        point, inside or out: flat arrays (point, feature, km), one row per pair at its nearest
        distance, sorted by point then feature; `point` indexes the flattened query. Distances
        as nearest_edge_km: exact, edges as great-circle arcs, cuts along ±180 not borders.
        Vectorised; meant for small radii (tens of km), where few edges are near."""
        lat, lon = np.broadcast_arrays(np.asarray(lats, dtype=np.float64), np.asarray(lons, dtype=np.float64))
        flat_lat, flat_lon = gm.normalise(lat.ravel(), lon.ravel())
        if not self.count:
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64), np.zeros(0)
        return self._boundary.near(flat_lat, flat_lon, float(radius_km))

    def nearest_boundary(self, lats, lons, max_km=None):
        """(feature, km, lat, lon) per point: the feature whose boundary is nearest, how far, and
        the nearest point of that boundary; ties to the lower feature; -1, inf, NaN, NaN where no
        boundary is within max_km. Distances as nearest_edge_km. Keeps the input's shape; plain
        Python numbers for a scalar."""
        lat, lon = np.broadcast_arrays(np.asarray(lats, dtype=np.float64), np.asarray(lons, dtype=np.float64))
        shape = lat.shape
        flat_lat, flat_lon = gm.normalise(lat.ravel(), lon.ravel())
        if self.count:
            out = self._boundary.nearest(flat_lat, flat_lon, None if max_km is None else float(max_km))
        else:
            n = len(flat_lat)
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
