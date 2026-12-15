"""Sandbox rendering spike, data side (docs/sandbox-rendering.md): the data each of the three
rendering options would put in the browser, made from real packs with the Python engine standing
in for the wasm engine (#17).

    uv run --with mapbox-vector-tile --with shapely python benchmarks/sandbox_render/produce.py \
        --packs /path/to/packs/2026.11.1 --out /tmp/spike [--tippecanoe "pixi exec ... tippecanoe"]

Writes, under --out:
  geojson/<layer>.json       option 1: the world-zoom "viewport" as GeoJSON, one file per layer
  mvt/<z>/<x>/<y>.pbf         option 2: vector tiles z0-MVT_MAXZOOM made on demand (here, all at once)
  full.geojsons               option 3 input: full-resolution GeoJSON lines for tippecanoe
  world.pmtiles               option 3: prebuilt with tippecanoe, when --tippecanoe is given
  produce.json                timings and sizes
"""

import argparse
import gzip
import json
import math
import shlex
import subprocess
import time
from pathlib import Path

from placewise.io.geojson import outline_geometry
from placewise.model import Outline
from placewise.packs import open_pack

# the layers the spike draws at world zoom: countries + admin1 + water, plus the disputed areas
LAYERS = (
    ("world", "countries"),
    ("world", "admin1"),
    ("world", "worldviews"),
    ("world-water", "marine"),
    ("world-water", "lakes"),
)
# properties carried into every option: labels, plus every per-view country code (worldview switch)
KEEP = ("id", "name", "adm0_a3", "country", "type")
VIEW_PREFIX = "adm0_a3_"
WORLD_SIMPLIFY_M = 5_000  # ~a quarter pixel at zoom 2 with 512 px tiles
MVT_MAXZOOM = 3
MVT_EXTENT = 4096
EARTH_M = 40_075_016.7


def features(packs, wanted):
    """(layer, properties, Outline) for every feature of the spike's layers."""
    opened = {}
    for pack_name, layer_name in wanted:
        if pack_name not in opened:
            opened[pack_name] = open_pack(next(packs.glob(f"{pack_name}-[0-9]*")))
        layer = opened[pack_name][layer_name]
        for i in range(len(layer)):
            feature = layer.feature(i)
            props = {
                k: v
                for k, v in feature.properties.items()
                if v is not None and (k in KEEP or k.startswith(VIEW_PREFIX))
            }
            rings = tuple(r for o in feature.outlines for r in o.rings)
            yield layer_name, props, Outline(rings)


def visible(items, tolerance_m):
    """The features at least two tolerances across (north-south or east-west, as at the equator):
    smaller ones are under a pixel or so at the zoom the tolerance is for, and are culled, as
    tippecanoe drops tiny polygons."""
    deg = 2 * tolerance_m / EARTH_M * 360
    for layer, props, outline in items:
        lats = [p[0] for r in outline.rings for p in r]
        lons = [p[1] for r in outline.rings for p in r]
        if max(lats) - min(lats) >= deg or max(lons) - min(lons) >= deg:
            yield layer, props, outline


def simplified_geometry(outline, tolerance_m):
    """outline_geometry simplified to `tolerance_m`, or to the largest fraction of it that keeps a
    ring: when every ring collapses, outline_geometry keeps the biggest one at full detail, which
    for a lake a few pixels wide is hundreds of vertices nobody sees."""
    best, best_n = None, math.inf
    while tolerance_m >= 50:
        geometry = outline_geometry(outline, tolerance_m)
        n = _vertices(geometry)
        if n >= best_n:
            break
        best, best_n = geometry, n
        tolerance_m /= 2
    return best or outline_geometry(outline, tolerance_m)


def _vertices(geometry):
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return sum(len(ring) for polygon in polygons for ring in polygon)


def option1(items, out):
    """Per layer, one FeatureCollection simplified for world zoom: what the engine would hand
    MapLibre's GeoJSON source (geojson-vt) for a whole-world viewport."""
    out.mkdir(parents=True, exist_ok=True)
    by_layer, started = {}, time.perf_counter()
    for layer, props, outline in visible(items, WORLD_SIMPLIFY_M):
        geometry = simplified_geometry(outline, WORLD_SIMPLIFY_M)
        by_layer.setdefault(layer, []).append({"type": "Feature", "geometry": geometry, "properties": props})
    sizes = {}
    for layer, feats in by_layer.items():
        body = json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")).encode()
        (out / f"{layer}.json").write_bytes(body)
        sizes[layer] = {"features": len(feats), "bytes": len(body), "gzip": len(gzip.compress(body, 6))}
    return {"seconds": time.perf_counter() - started, "layers": sizes}


def option2(items, out):
    """Vector tiles z0..MVT_MAXZOOM, each simplified to about a pixel at its zoom and clipped to
    the tile with a buffer: what an engine emitting MVT would make per tile request."""
    import mapbox_vector_tile
    from shapely.geometry import box, shape

    started = time.perf_counter()
    simplified = {}
    for z in range(MVT_MAXZOOM + 1):
        px_m = EARTH_M / (512 * 2**z)
        simplified[z] = [
            (layer, props, shape(simplified_geometry(outline, px_m)).buffer(0))
            for layer, props, outline in visible(items, px_m)
        ]
    prepared = time.perf_counter() - started
    tiles, total, total_gz, encode_s = 0, 0, 0, 0.0
    for z, feats in simplified.items():
        n = 2**z
        for x in range(n):
            for y in range(n):
                t0 = time.perf_counter()
                west, east = x / n * 360 - 180, (x + 1) / n * 360 - 180
                north, south = _tile_lat(y, n), _tile_lat(y + 1, n)
                buf = (east - west) * 8 / 256
                clip = box(west - buf, max(south - buf, -85.06), east + buf, min(north + buf, 85.06))
                layers = {}
                for layer, props, geom in feats:
                    if not geom.intersects(clip):
                        continue
                    part = _mercator_tile(geom.intersection(clip), z, x, y)
                    if not part.is_empty:
                        layers.setdefault(layer, []).append({"geometry": part, "properties": props})
                body = mapbox_vector_tile.encode(
                    [{"name": k, "features": v} for k, v in layers.items()],
                    default_options={"extents": MVT_EXTENT, "y_coord_down": True, "quantize_bounds": None},
                )
                encode_s += time.perf_counter() - t0
                path = out / str(z) / str(x) / f"{y}.pbf"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                tiles += 1
                total += len(body)
                total_gz += len(gzip.compress(body, 6))
    return {
        "simplify_seconds": prepared,
        "encode_seconds": encode_s,
        "tiles": tiles,
        "bytes": total,
        "gzip": total_gz,
        "per_tile_ms": encode_s / tiles * 1000,
    }


def _tile_lat(y, n):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))


def _mercator_tile(geom, z, x, y):
    """Lon/lat geometry to tile pixel coordinates (0..MVT_EXTENT, y down)."""
    from shapely.ops import transform

    n = 2**z

    def project(lon, lat, *_):
        import numpy as np

        lat = np.clip(lat, -85.0511, 85.0511)
        px = ((np.asarray(lon) + 180) / 360 * n - x) * MVT_EXTENT
        rad = np.radians(lat)
        py = ((1 - np.log(np.tan(rad) + 1 / np.cos(rad)) / math.pi) / 2 * n - y) * MVT_EXTENT
        return px, py

    return transform(project, geom)


def option3_input(items, path):
    """Full-resolution GeoJSON lines, one feature per line, with a tippecanoe layer name."""
    started = time.perf_counter()
    with path.open("w", encoding="utf-8") as f:
        for layer, props, outline in items:
            feature = {
                "type": "Feature",
                "tippecanoe": {"layer": layer},
                "geometry": outline_geometry(outline),
                "properties": props,
            }
            f.write(json.dumps(feature, separators=(",", ":")) + "\n")
    return {"seconds": time.perf_counter() - started, "bytes": path.stat().st_size}


def option3(tippecanoe, source, out):
    started = time.perf_counter()
    cmd = [
        *shlex.split(tippecanoe),
        "-o", str(out), "--force", "-Z0", "-z10", "--detect-shared-borders",
        "--coalesce-densest-as-needed", "--extend-zooms-if-still-dropping", "--quiet",
        str(source),
    ]  # fmt: skip
    subprocess.run(cmd, check=True)
    return {"seconds": time.perf_counter() - started, "bytes": out.stat().st_size, "zooms": "0-10"}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--packs", type=Path, required=True, help="folder of <name>-<version> packs")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tippecanoe", help="command that runs tippecanoe (option 3 is skipped without)")
    parser.add_argument("--skip-option3-input", action="store_true", help="keep an existing full.geojsons")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    items = list(features(args.packs, LAYERS))
    report = {"read_seconds": time.perf_counter() - t0, "features": len(items)}
    report["option1"] = option1(items, args.out / "geojson")
    print("option 1", report["option1"], flush=True)
    report["option2"] = option2(items, args.out / "mvt")
    print("option 2", report["option2"], flush=True)
    if not args.skip_option3_input:
        report["option3_input"] = option3_input(items, args.out / "full.geojsons")
    if args.tippecanoe:
        report["option3"] = option3(args.tippecanoe, args.out / "full.geojsons", args.out / "world.pmtiles")
        print("option 3", report["option3"], flush=True)
    old = args.out / "produce.json"
    merged = {**(json.loads(old.read_text()) if old.exists() else {}), **report}
    old.write_text(json.dumps(merged, indent=2))


if __name__ == "__main__":
    main()
