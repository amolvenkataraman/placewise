"""Where people live: GHS-POP 2025 (JRC, CC BY 4.0) summed into 500 m squares, for weighing measurements
and saying how many people a drawn border covers. No grid value reaches a pack.

Read from the 100 m tiles of the Source Cooperative mirror; needs tifffile and imagecodecs (LERC).
"""

import io
import logging
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ...projection import WORLD_MOLLWEIDE
from ...towns import country_codes
from .remote import Ranges

log = logging.getLogger(__name__)
MIRROR = "https://s3.us-west-2.amazonaws.com/us-west-2.opendata.source.coop/nlebovits/ghsl/pop-2025"
TILE = "GHS_POP_E2025_GLOBE_R2023A_54009_100_V1_0"
CELL_M, BLOCK = 100.0, 5
BAND = 100 * BLOCK  # rows
MIN_PEOPLE = 0.5  # a square with fewer is empty


def kept(country, cache_dir):
    """Where `of_country` keeps a country's squares."""
    return Path(cache_dir) / f"people-{country}.npz"


def of_country(world, country, box, cache_dir):
    """`squares` of one country, kept as `<cache_dir>/people-<country>.npz` between runs."""
    path = kept(country, cache_dir)
    if not path.is_file():
        lat, lon, people = squares(box, cache_dir)
        keep = country_codes(world)(lon, lat) == country
        part = path.with_name(f"part-{path.name}")
        np.savez(part, lat=lat[keep], lon=lon[keep], people=people[keep])
        part.replace(path)
    with np.load(path) as found:
        return found["lat"], found["lon"], found["people"]


def squares(box, cache_dir):
    """(lat, lon, people) of every inhabited 500 m square in `box` (west, south, east, north), each at
    its people's centre."""
    import tifffile

    west, south, east, north = box
    items = Path(cache_dir) / "ghs-pop-2025-items.parquet"
    if not items.is_file():
        items.parent.mkdir(parents=True, exist_ok=True)
        items.write_bytes(Ranges(f"{MIRROR}/items.parquet").read())
    index = pq.read_table(items, columns=["id", "bbox", "proj:bbox"]).to_pylist()
    parts = []
    for item in sorted(index, key=lambda i: i["id"]):
        b = item["bbox"]
        if b["xmax"] < west or b["xmin"] > east or b["ymax"] < south or b["ymin"] > north:
            continue
        name = item["id"].removeprefix("pop-2025-")
        data = Ranges(f"{MIRROR}/{item['id']}/{TILE}_{name}.tif").read()
        x0, _, _, y1 = item["proj:bbox"]
        grid = tifffile.imread(io.BytesIO(data), key=0)
        parts.append(_squares(grid, x0, y1, box))
        log.info("ghs-pop %s: %d squares, %.1f M people", name, len(parts[-1][0]), parts[-1][2].sum() / 1e6)
    if not parts:
        return tuple(np.zeros(0) for _ in range(3))
    return tuple(np.concatenate([p[k] for p in parts]) for k in range(3))


def _squares(grid, x0, y1, box):
    """A tile's inhabited squares in the box, BAND rows at a time: a whole tile in float64 is 800 MB."""
    parts = [_band(grid[top : top + BAND], top, x0, y1, box) for top in range(0, len(grid), BAND)]
    return tuple(np.concatenate([p[k] for p in parts]) for k in range(3))


def _band(grid, top, x0, y1, box):
    grid = np.where(grid > 0, grid, 0).astype(np.float64)
    h, w = (n // BLOCK for n in grid.shape)
    cut = grid[: h * BLOCK, : w * BLOCK].reshape(h, BLOCK, w, BLOCK)
    people = cut.sum((1, 3))
    middle = np.arange(BLOCK) + 0.5
    r, c = np.nonzero(people >= MIN_PEOPLE)
    down = (cut.sum(3) * middle[None, :, None]).sum(1)[r, c] / people[r, c] + r * BLOCK + top
    right = (cut.sum(1) * middle[None, None, :]).sum(2)[r, c] / people[r, c] + c * BLOCK
    lon, lat = WORLD_MOLLWEIDE.inverse(x0 + right * CELL_M, y1 - down * CELL_M)
    west, south, east, north = box
    keep = (lat >= south) & (lat <= north) & (lon >= west) & (lon <= east)
    return lat[keep], lon[keep], people[r, c][keep]
