"""The cells coverage is measured on: GHS-POP's population grid, summed into square blocks.

GHS-POP R2023A (source `ghsl-pop`, packbuild/sources: the registry's coverage.json) is a World
Mollweide (ESRI:54009) grid of 1 km cells holding residential population; cells over the sea and
outside the projection's ellipse hold the no-data value (-200), so the cells with data are the
grid's land. A block of `block` x `block` grid cells becomes one coverage cell:

- population: the sum of its cells' populations;
- area: its land cells times one cell's area (Mollweide is equal-area, so every 1 km cell is
  1 km² of the projection's sphere, radius 6,378,137 m);
- position: the block's centre, unprojected; the block counts wholly where its centre falls.

A block with no land cell is not a coverage cell. `block=1` keeps the grid's own cells; larger
blocks are faster and coarser: a country smaller than a block may hold no block's centre, and its
shares are then None (unmeasured).
"""

import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from packbuild.projection import WORLD_MOLLWEIDE
from packbuild.sources.ghsl.geotiff import GeoTiff

SOURCE = "ghsl-pop"
DOWNLOAD = "pop"
CRS = "Mollweide"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
# the statement of changes CC BY 4.0 asks for, carried by every report
CHANGES = (
    "summed into square blocks placed at their centres; only per-country population and land totals "
    "and coverage shares are published, no grid values"
)


@dataclass
class Cells:
    """Coverage cells: centres (WGS84 degrees), population (people) and land area (km²)."""

    lat: np.ndarray
    lon: np.ndarray
    population: np.ndarray
    area: np.ndarray

    def __len__(self):
        return len(self.lat)

    def subset(self, keep):
        return Cells(self.lat[keep], self.lon[keep], self.population[keep], self.area[keep])


def open_grid(path):
    """The GeoTiff of a GHS-POP download: the .zip as JRC publishes it, or its .tif."""
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".tif"))
            tif = GeoTiff(z.read(name))
    else:
        tif = GeoTiff(path.read_bytes())
    if CRS not in tif.crs_text:
        raise ValueError(f"{path.name}: expected a World Mollweide grid, got {tif.crs_text[:80]!r}")
    return tif


def blocks(tif, block=1):
    """Cells, one batch per band of `block` rows' worth of the grid's row bands, top down."""
    if block < 1:
        raise ValueError(f"block must be at least 1, not {block}")
    pending, pending_top = None, 0
    for top, band in tif.row_bands():
        if pending is None:
            pending, pending_top = band, top
        else:
            pending = np.concatenate([pending, band])
        whole = len(pending) - len(pending) % block
        if whole:
            yield aggregate(pending[:whole], pending_top, tif, block)
            pending, pending_top = pending[whole:], pending_top + whole
            if not len(pending):
                pending = None
    if pending is not None and len(pending):
        yield aggregate(pending, pending_top, tif, block)


def aggregate(rows, top, tif, block):
    """The coverage cells of grid rows `rows` (2-d) starting at grid row `top`."""
    grid, nodata = tif.grid, tif.nodata
    values = np.asarray(rows, dtype=np.float64)
    land = np.isfinite(values)
    if nodata is not None:
        land &= values != nodata
    people = np.where(land & (values > 0), values, 0.0)
    h, w = values.shape
    hb, wb = -(-h // block), -(-w // block)
    pad = ((0, hb * block - h), (0, wb * block - w))
    land = np.pad(land, pad).reshape(hb, block, wb, block).sum(axis=(1, 3))
    people = np.pad(people, pad).reshape(hb, block, wb, block).sum(axis=(1, 3))
    r, c = np.nonzero(land)
    x = grid.x0 + (c * block + block / 2) * grid.dx
    y = grid.y0 - (top + r * block + block / 2) * grid.dy
    lon, lat = WORLD_MOLLWEIDE.inverse(x, y)
    cell_km2 = grid.dx * grid.dy / 1e6
    return Cells(lat, lon, people[r, c], land[r, c] * cell_km2)
