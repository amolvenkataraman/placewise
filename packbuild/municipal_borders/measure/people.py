"""Where a country's people live: GHS-POP 2025 (100 m, CC BY 4.0; the registry's `ghsl-pop` product,
a later epoch) summed into 500 m cells, each placed at its people's centre, with the country
placewise answers there.

A country's cells come from the 1,000 km tiles its outline reaches. Each tile is read once and kept
in the cache as `ghs-pop-2025/<tile>.npz`: `lat`, `lon`, `people`, `country` (ISO 3166-1 alpha-2,
de facto), so the countries sharing a tile share the work.
"""

import logging
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from placewise.model import Settings

from ...projection import WORLD_MOLLWEIDE

log = logging.getLogger(__name__)
BASE = "https://s3.us-west-2.amazonaws.com/us-west-2.opendata.source.coop/nlebovits/ghsl/pop-2025"
NAME = "GHS_POP_E2025_GLOBE_R2023A_54009_100_V1_0_{tile}.tif"
X0, Y0, SPAN = -18_041_000, 9_000_000, 1_000_000  # the tile grid, metres in World Mollweide
BLOCK = 5  # 100 m cells to a side


@dataclass
class Cells:
    lat: np.ndarray
    lon: np.ndarray
    people: np.ndarray

    def __len__(self):
        return len(self.lat)


def tiles(rings):
    """The names of the tiles that polygons' (n, 2) (lon, lat) rings may reach, their boxes' tiles."""
    out = set()
    for ring in rings:
        lon, lat = ring[:, 0], ring[:, 1]
        x, y = WORLD_MOLLWEIDE.forward(lon, lat)
        cols = range(int((x.min() - X0) // SPAN) + 1, int((x.max() - X0) // SPAN) + 2)
        rows = range(int((Y0 - y.max()) // SPAN) + 1, int((Y0 - y.min()) // SPAN) + 2)
        out |= {f"R{r}_C{c}" for r in rows for c in cols}
    return sorted(out)


def country_rings(world, iso2):
    """The (lon, lat) shells of a country in the world pack's `countries` layer."""
    layer = world["countries"]
    rows = np.flatnonzero(layer.column("iso2") == iso2)
    shells = (o.rings[0] for r in rows.tolist() for o in layer.feature(r).outlines)
    return [np.array([(lo, la) for la, lo in ring]) for ring in shells]


def sums(values, nodata, x0, y0, step, block=BLOCK):
    """`block` x `block` sums of a grid of people: (x, y, people) of the cells with any, each at its
    people's centre (projected metres). `x0`, `y0` is the grid's top left corner."""
    v = np.where((values > 0) & (values != nodata), values, 0.0).astype(np.float64)
    h, w = (n - n % block for n in v.shape)
    v = v[:h, :w]

    def total(a):
        return a.reshape(h // block, block, w // block, block).sum(axis=(1, 3))

    people = total(v)
    r, c = np.nonzero(people)
    xs = x0 + (np.arange(w) + 0.5) * step
    ys = y0 - (np.arange(h) + 0.5) * step
    p = people[r, c]
    return total(v * xs)[r, c] / p, total(v * ys[:, None])[r, c] / p, p


class Holder:
    """The country the world pack answers at points (de facto), as ISO 3166-1 alpha-2."""

    def __init__(self, world_path):
        from placewise.constants import lookup
        from placewise.engine import Geocoder

        self.admin = Geocoder(packs=[world_path], settings=Settings()).admin
        self.view = (lookup.DE_FACTO,)
        self.codes = np.array([*self.admin.worldviews.code, ""], dtype=object)

    def at(self, lat, lon, batch=500_000):
        out = []
        for k in range(0, len(lat), batch):
            a = {}
            self.admin.answer(a, lat[k : k + batch], lon[k : k + batch], self.view)
            out.append(self.codes[a["view"]])
        return np.concatenate(out) if out else np.zeros(0, dtype=object)


def _tile(tile, folder, holder):
    """The cached cells of a tile, or None where GHS-POP has none (open sea)."""
    path = folder / f"{tile}.npz"
    if path.exists():
        with np.load(path) as z:
            return {k: z[k] for k in z.files}
    import rasterio
    from rasterio.io import MemoryFile

    url = f"{BASE}/pop-2025-{tile}/{NAME.format(tile=tile)}"
    try:
        with urllib.request.urlopen(url, timeout=300) as r:
            data = r.read()
    except urllib.error.HTTPError as err:
        if err.code not in (403, 404):
            raise
        return None
    with rasterio.Env(GDAL_CACHEMAX=128), MemoryFile(data) as f, f.open() as tif:
        t, parts = tif.transform, []
        for top in range(0, tif.height, 1000):
            window = rasterio.windows.Window(0, top, tif.width, min(1000, tif.height - top))
            parts.append(sums(tif.read(1, window=window), tif.nodata, t.c, t.f - top * t.a, t.a))
    x, y, people = (np.concatenate(p) for p in zip(*parts, strict=True))
    lon, lat = WORLD_MOLLWEIDE.inverse(x, y)
    out = {
        "lat": lat.astype(np.float64),
        "lon": lon.astype(np.float64),
        "people": people.astype(np.float32),
        "country": holder.at(lat, lon).astype("U2"),
    }
    tmp = folder / f"{tile}.{os.getpid()}.tmp.npz"
    np.savez_compressed(tmp, **out)
    tmp.replace(path)
    log.info("people: tile %s, %d cells", tile, len(lat))
    return out


def cells(cache, world_path, iso2):
    """The Cells where a country's people live."""
    from placewise.packs import open_pack

    folder = Path(cache) / "ghs-pop-2025"
    folder.mkdir(parents=True, exist_ok=True)
    found, holder = [], None
    for tile in tiles(country_rings(open_pack(world_path), iso2)):
        if not re.fullmatch(r"R(1[0-8]|[1-9])_C(3[0-6]|[12]\d|[1-9])", tile):
            continue
        if holder is None and not (folder / f"{tile}.npz").exists():
            holder = Holder(world_path)
        got = _tile(tile, folder, holder)
        if got is not None:
            ours = got["country"] == iso2
            found.append([got[k][ours] for k in ("lat", "lon", "people")])
    if not found:
        return Cells(*(np.zeros(0),) * 3)
    return Cells(*(np.concatenate(c) for c in zip(*found, strict=True)))
