"""Nearest-neighbour and radius search over points on the sphere, with exact haversine distances,
answered by the compiled index (placewise._core.PointIndex, crates/placewise-pack, points.rs): a
k-d tree over the points' unit vectors, whose chord bounds decide only which points are measured.
"""

import numpy as np

from placewise.geo import validate

from ._lazy import once


class PointIndex:
    """Exact k-nearest and radius search over a fixed set of points (WGS84 degrees), with
    haversine distances in km on the mean-radius sphere.

        index = PointIndex(lats, lons)
        idx, km = index.nearest(qlats, qlons, k=3, max_km=50)
        idx, km = index.within(lat, lon, 25)

    Indexes are positions in the arrays given. `cell_deg` is accepted for compatibility and
    changes nothing (the index has no grid)."""

    def __init__(self, lat, lon, cell_deg=None):
        lat = np.array(lat, dtype=np.float64).ravel()
        lon = np.array(lon, dtype=np.float64).ravel()
        if lat.shape != lon.shape:
            raise ValueError(f"{len(lat)} latitudes but {len(lon)} longitudes")
        if len(lat):
            validate(lat, lon)
        if cell_deg is not None and not 0 < cell_deg <= 180:
            raise ValueError("cell_deg must be in (0, 180]")
        lat.flags.writeable = lon.flags.writeable = False
        self.lat, self.lon = lat, lon
        self.cell_deg = None if cell_deg is None else float(cell_deg)

    @once
    def _index(self):
        from placewise import _core

        return _core.PointIndex(self.lat, self.lon)

    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop("_index", None)  # compiled; rebuilt on first use after unpickling
        return state

    def __len__(self):
        return len(self.lat)

    def __repr__(self):
        return f"<PointIndex {len(self)} points>"

    def nearest(self, lat, lon, k=1, max_km=None):
        """(indexes, distances_km) of the k nearest points to each query point, nearest first, ties
        to the lower index; -1 and inf where there are fewer than k (within max_km). Shapes: the
        query's, plus a trailing k axis when k > 1; plain int and float for a scalar query with
        k=1. Longitudes outside ±180 wrap; non-finite or out-of-range points find nothing."""
        if k < 1:
            raise ValueError("k must be at least 1")
        lat, lon = np.broadcast_arrays(np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64))
        shape, k = lat.shape, int(k)
        idx, dist = self._index.nearest(
            np.ascontiguousarray(lat.ravel()),
            np.ascontiguousarray(lon.ravel()),
            k,
            None if max_km is None else float(max_km),
        )
        if k > 1:
            return idx.reshape((*shape, k)), dist.reshape((*shape, k))
        idx, dist = idx.reshape(shape), dist.reshape(shape)
        return (int(idx), float(dist)) if not shape else (idx, dist)

    def within(self, lat, lon, radius_km):
        """(indexes, distances_km) of every point within radius_km of one point, nearest first,
        ties to the lower index."""
        return self._index.within(float(lat), float(lon), float(radius_km))
