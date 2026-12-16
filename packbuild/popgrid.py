"""GHS-POP's residential population on a latitude/longitude grid, for asking how many people live
at or near a point (packbuild.world_admin's adaptive simplification and population-weighted
check). Read from the registry's `ghsl-pop` download (packbuild.coverage.grid); nothing of the
grid is published.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np


class Population:
    """GHS-POP's residential population on a latitude/longitude grid of `1 / per_degree`
    degree cells (default 1/30, about 3.7 km): people per km² of land, 0 over the sea."""

    def __init__(self, density, per_degree):
        self.density_grid, self.per_degree = density, per_degree

    @classmethod
    def load(cls, path, per_degree=30, block=3, cache=None):
        """From a GHS-POP .zip or .tif (packbuild.coverage.grid), summed over `block` x `block`
        km blocks placed at their centres; `cache` (.npz) keeps the grid between runs."""
        if cache is not None and Path(cache).is_file():
            with np.load(cache) as z:
                if int(z["per_degree"]) == per_degree:
                    return cls(z["density"], per_degree)
        from .coverage import grid

        shape = (180 * per_degree, 360 * per_degree)
        people = np.zeros(shape, dtype=np.float64)
        land = np.zeros(shape, dtype=np.float64)
        for cells in grid.blocks(grid.open_grid(path), block):
            r, c = cls._cell(cells.lat, cells.lon, per_degree)
            np.add.at(people, (r, c), cells.population)
            np.add.at(land, (r, c), cells.area)
        with np.errstate(invalid="ignore", divide="ignore"):
            density = np.where(land > 0, people / land, 0.0).astype(np.float32)
        if cache is not None:
            np.savez(cache, density=density, per_degree=per_degree)
        return cls(density, per_degree)

    @staticmethod
    def _cell(lat, lon, per_degree):
        r = ((90.0 - np.asarray(lat, np.float64)) * per_degree).astype(np.int64)
        c = ((np.asarray(lon, np.float64) + 180.0) * per_degree).astype(np.int64)
        return np.clip(r, 0, 180 * per_degree - 1), np.clip(c, 0, 360 * per_degree - 1)

    def density(self, lat, lon):
        """People per km² at points (degrees)."""
        return self.density_grid[self._cell(lat, lon, self.per_degree)]

    def near(self, lat, lon, threshold, reach=1):
        """Whether the cell of each point (degrees), or one within `reach` cells of it, has at
        least `threshold` people per km²."""
        hot = self.density_grid >= threshold
        r, c = self._cell(lat, lon, self.per_degree)
        out = np.zeros(len(r), dtype=bool)
        h, w = hot.shape
        for dr in range(-reach, reach + 1):
            for dc in range(-reach, reach + 1):
                out |= hot[np.clip(r + dr, 0, h - 1), (c + dc) % w]
        return out


@dataclass
class Adaptive:
    """Borders through populated cells (a vertex in or beside a cell of at least `threshold`
    people per km²) simplified to `tolerance_m`, the rest to packbuild.world_admin's looser one."""

    population: Population
    tolerance_m: float
    threshold: float = 10.0

    def near(self, lat_e7, lon_e7):
        return self.population.near(np.asarray(lat_e7) / 1e7, np.asarray(lon_e7) / 1e7, self.threshold)


def download():
    """The registry's GHS-POP download (the archive's copy under $PACKBUILD_ARCHIVE)."""
    from .coverage import grid
    from .fetch import DEFAULT_CACHE, fetch
    from .sources import url

    return fetch(url(grid.SOURCE, grid.DOWNLOAD), DEFAULT_CACHE / grid.SOURCE, timeout=900)
