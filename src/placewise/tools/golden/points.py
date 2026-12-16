"""The corpus's point sets: where reverse lookups are asked.

- `e2e`: every (lat, lon) pair written in tests/e2e, found by reading the test modules' syntax;
- `borders`: points on and either side of every country outline (land borders and coastlines) and
  the US, Canadian and Indian state lines, spaced evenly along each layer's rings;
- `disputed`: the same along the world pack's disputed areas, asked under every worldview;
- `edges`: the antimeridian, both poles and the null point;
- `uniform`: points uniform by area over the whole sphere, land and sea, from a fixed seed.

Coordinates are rounded to 7 decimals (the packs' own e7 precision), so the same arguments give
the same points; a corpus also records each point, and `--queries-from` reuses them exactly.
"""

import ast
import json
from pathlib import Path

import numpy as np

from placewise.constants import packs as consts

DECIMALS = 7
# offset either side of a sampled line, in degrees (~110 m of latitude)
OFFSET_DEG = 0.001
# (pack, layer) outlines sampled for `borders`, with each one's share of the samples
BORDER_LAYERS = (
    ("world", "countries", 0.5),
    ("usa", "states", 0.2),
    ("can", "provinces", 0.15),
    ("ind", "states", 0.15),
)
DISPUTED_LAYER = ("world", "worldviews")


def e2e_points(e2e_dir):
    """Every (lat, lon) literal pair in the e2e tests: two float literals (signs allowed) within
    range, in a tuple or list, deduplicated, in file then source order."""
    found = {}
    for path in sorted(Path(e2e_dir).glob("*.py")):
        pairs = []
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
            if isinstance(node, ast.Tuple | ast.List) and len(node.elts) == 2:
                lat, lon = (_number(n) for n in node.elts)
                if isinstance(lat, float) and isinstance(lon, float) and abs(lat) <= 90 and abs(lon) <= 180:
                    pairs.append(((node.lineno, node.col_offset), (lat, lon)))
        for _at, point in sorted(pairs):  # ast.walk is breadth-first; keep the source's order
            found.setdefault(point, None)
    return list(found)


def _number(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = _number(node.operand)
        return None if value is None else -value
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    return None


def search_cases(e2e_dir):
    """The search-quality cases: (text, options) pairs."""
    data = json.loads((Path(e2e_dir) / "search_quality_cases.json").read_text(encoding="utf-8"))
    return [(case["q"], case.get("options", {})) for case in data["cases"]]


def ring_samples(layer_dir, count):
    """About `count` points spaced evenly along every ring of a polygon layer, each with the two
    points OFFSET_DEG either side of it (perpendicular, in degrees): 3 x count points."""
    geom = Path(layer_dir) / consts.GEOM_DIR
    lat = np.load(geom / "lat.npy").astype(np.float64) / consts.E7
    lon = np.load(geom / "lon.npy").astype(np.float64) / consts.E7
    ring = np.load(geom / "ring.npy")
    starts, ends = ring[:-1], ring[1:]
    nxt = np.arange(1, len(lat) + 1)
    nxt[ends - 1] = starts  # rings close implicitly
    dlat, dlon = lat[nxt] - lat, lon[nxt] - lon
    dlon[np.abs(dlon) > 180] = 0.0  # the split at ±180 isn't a real edge
    length = np.hypot(dlat, dlon)
    total = float(length.sum())
    if count <= 0 or total == 0:
        return []
    step = total / count
    edge_end = np.cumsum(length)
    at = (np.arange(count) + 0.5) * step  # distance along all rings, end to end
    # the first edge ending past each distance; never a zero-length one, as its end equals the last
    edge = np.searchsorted(edge_end, at, side="right")
    edge = edge[edge < len(length)]
    seg = length[edge]
    t = (at[: len(edge)] - (edge_end[edge] - seg)) / seg
    on_lat, on_lon = lat[edge] + t * dlat[edge], lon[edge] + t * dlon[edge]
    off_lat, off_lon = -dlon[edge] / seg * OFFSET_DEG, dlat[edge] / seg * OFFSET_DEG
    sides = [np.column_stack((on_lat + s * off_lat, on_lon + s * off_lon)) for s in (0.0, 1.0, -1.0)]
    return _clean(np.stack(sides, axis=1).reshape(-1, 2))  # on the line, left, right per sample


def edge_points():
    """The antimeridian (four longitudes either side of it, every half degree of latitude), both
    poles (every 15 degrees of longitude, at and next to them) and (0, 0)."""
    points = []
    for lon in (-180.0, -179.9999, 179.9999, 180.0):
        points += [(lat / 2, lon) for lat in range(-179, 180)]
    for lat in (-90.0, -89.9999, 89.9999, 90.0):
        points += [(lat, float(lon)) for lon in range(-180, 181, 15)]
    points.append((0.0, 0.0))
    return _clean(np.array(points))


def uniform_points(count, seed):
    """`count` points uniform by area on the sphere (latitude from arcsin of a uniform z)."""
    rng = np.random.default_rng(seed)
    z = rng.random(count) * 2 - 1
    lon = rng.random(count) * 360 - 180
    return _clean(np.column_stack((np.degrees(np.arcsin(z)), lon)))


def _clean(array):
    array = np.round(np.asarray(array, dtype=np.float64), DECIMALS)
    array[:, 0] = np.clip(array[:, 0], -90, 90)
    array[:, 1] = np.clip(array[:, 1], -180, 180)
    array += 0.0  # no negative zeros
    return [(float(a), float(b)) for a, b in array]


def worldview_codes(world_dir):
    """The views the world pack's disputed-areas layer has a column for ("AR" ... "VN"), without
    the UN and WB columns placewise does not offer (constants.worldviews.DROPPED_VIEWS)."""
    from placewise.constants.worldviews import DROPPED_VIEWS

    meta = json.loads((Path(world_dir) / DISPUTED_LAYER[1] / "layer.json").read_text(encoding="utf-8"))
    views = (f.removeprefix("adm0_a3_").upper() for f in meta["fields"] if f.startswith("adm0_a3_"))
    return sorted(v for v in views if v not in DROPPED_VIEWS)
