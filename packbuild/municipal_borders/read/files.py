"""The border files a record names: downloaded once into the cache, checked against the record's
SHA-256, and read as rows (`Table`). GeoParquet is read with pyarrow, everything else with pyogrio
(GDAL), and a published pack's layer with placewise itself.
"""

import json
import logging
import os
import shutil
import urllib.request
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA3

from ... import archive, gpkg
from ...osm import attr
from .. import record as rec
from . import members

log = logging.getLogger(__name__)
_SUFFIX = {
    "geoparquet": ".parquet", "geojson": ".geojson", "topojson": ".topojson", "flatgeobuf": ".fgb",
    "geopackage": ".gpkg", "sqlite": ".sqlite", "shapefile": ".shp.zip", "filegdb": ".gdb.zip",
}  # fmt: skip
_LON_LAT = ("CRS84", "WGS 84", "WGS84", "GCS_WGS_1984")


@dataclass
class Table:
    """Rows of a border file: `columns` {name: [value, ...]}, `polys` per row its polygons, each a
    list of (n, 2) (lon, lat) rings, shell first."""

    columns: dict
    polys: list

    def __len__(self):
        return len(self.polys)


def local(layer, folder):
    """The path of a layer's file in the cache, downloaded if need be and checked (RecordError when
    the bytes are not the ones the record was checked with)."""
    suffix = Path(layer["url"]).suffix if "member" in layer else _SUFFIX[layer["format"]]
    path = Path(folder) / "files" / (layer["sha256"][:16] + suffix)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
        with open(tmp, "wb") as f:
            for url in (layer["url"], *layer.get("pages", ())):
                log.info("downloading %s", url)
                with urllib.request.urlopen(url, timeout=600) as r:
                    shutil.copyfileobj(r, f, 1 << 20)
        sha, size = archive.digest(tmp)
        if (sha, size) != (layer["sha256"], layer["size"]):
            tmp.unlink()
            raise rec.RecordError(
                f"{layer['url']} has SHA-256 {sha} and {size} bytes, not the record's: the publisher "
                "changed it. Look at what changed, then put the new values in the record"
            )
        if "pages" in layer:
            _join(tmp)
        tmp.replace(path)
    return path


def _join(path):
    """Make one GeoJSON file of the pages written one after another in `path`, in their one `crs`."""
    text, at, features, crs = path.read_text(encoding="utf-8").strip(), 0, [], []
    while at < len(text):
        page, at = json.JSONDecoder().raw_decode(text, at)
        features += page["features"]
        crs.append(page.get("crs"))
        at += len(text[at : at + 80]) - len(text[at : at + 80].lstrip())
    if any(c != crs[0] for c in crs):
        raise rec.RecordError(f"the pages are not all in the coordinates of the first: {crs}")
    about = {"type": "FeatureCollection", **({"crs": crs[0]} if crs[0] else {})}
    path.write_text(json.dumps({**about, "features": features}), encoding="utf-8")


def wanted(layer, extra=()):
    """The columns a build reads of a layer: id, names, type and the record's `extra`."""
    out = [layer["id"]["column"], *(n["column"] for n in layer["names"]), *extra]
    if "column" in layer.get("type", {}):
        out.append(layer["type"]["column"])
    return list(dict.fromkeys(out))


def read(layer, folder, columns):
    """The Table of a downloaded layer (every format but `pack`)."""
    path = local(layer, folder)
    inside = layer.get("member")
    if inside and layer["format"] != "shapefile":  # a shapefile is several files: read in its zip
        path = members.extract(path, inside)
    if layer["format"] == "geoparquet":
        return _joined(layer, geoparquet(path, columns))
    source = str(path)
    if layer["format"] == "shapefile" and inside:
        source = f"/vsizip/{path}/{inside}"
    elif layer["format"] in ("shapefile", "filegdb") and not inside:
        source = f"/vsizip/{path}"
    values, polys = attr._ogr(source, layer.get("layer"), columns, encoding=layer.get("encoding"))
    if missing := sorted(set(columns) - set(values)):
        raise rec.RecordError(f"{layer['url']} has no column {', '.join(missing)}")
    return _joined(layer, Table({c: [_plain(v) for v in values[c].tolist()] for c in columns}, polys))


def _joined(layer, table):
    """The rows of one id joined where the record says so (`join`), or the units a later law merged
    (`merged`: the unit they became comes first, for its name and columns; the first of them, where
    the file doesn't have it, as Vienna's districts without Vienna)."""
    column, merged = layer["id"]["column"], layer.get("merged", {})
    if merged:
        ids = table.columns[column]
        parts = list(merged.values())
        new = {i for i in parts if parts.count(i) > 1}  # a number the law gave: more than one unit has it
        if lost := sorted({*merged, *parts} - {*ids, *new}):
            raise rec.RecordError(f"{layer['url']}: merged names no unit of the file: {', '.join(lost)}")
        order = sorted(range(len(ids)), key=lambda k: ids[k] in merged)
        table = Table({c: [v[k] for k in order] for c, v in table.columns.items()},
                      [table.polys[k] for k in order])  # fmt: skip
        table.columns[column] = [merged.get(i, i) for i in table.columns[column]]
    return members.join(table, column) if merged or layer.get("join") else table


def geoparquet(path, columns):
    """A GeoParquet file (1.0 or 1.1, WKB geometry in longitude/latitude) as a Table."""
    import pyarrow.parquet as pq

    f = pq.ParquetFile(path)
    if missing := sorted(set(columns) - set(f.schema_arrow.names)):
        raise rec.RecordError(f"{Path(path).name} has no column {', '.join(missing)}")
    geo = json.loads((f.schema_arrow.metadata or {}).get(b"geo", b"{}"))
    key = geo.get("primary_column", "geometry")
    about = geo.get("columns", {}).get(key, {})
    crs = about.get("crs")
    if crs is not None and not any(n in json.dumps(crs)[:400] for n in _LON_LAT):
        raise rec.RecordError(f"{Path(path).name} is not in WGS 84 longitude/latitude: {str(crs)[:120]}")
    if about.get("encoding", "WKB") != "WKB":
        raise rec.RecordError(f"{Path(path).name}: geometry encoding {about['encoding']} is not read")
    out, polys = {c: [] for c in columns}, []
    for batch in f.iter_batches(batch_size=2000, columns=[*columns, key]):
        for c in columns:
            out[c] += [_plain(v) for v in batch.column(c).to_pylist()]
        for wkb in batch.column(key):
            blob = wkb.as_buffer() if wkb.is_valid else None
            polys.append(gpkg._wkb(memoryview(blob), 0)[0] if blob else [])
    return Table(out, polys)


def _plain(v):
    """A column's value as text; missing ones as ""."""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    text = str(v).strip()
    return "" if text in ("None", "<Null>", "NULL") else text


def pack_path(packs, name):
    """The published pack `name` in the folder `packs`."""
    found = sorted(p for p in Path(packs).glob(f"{name}-2*.pw") if p.name[len(name) + 1 :][:1].isdigit())
    if not found:
        raise FileNotFoundError(f"no pack {name} in {packs} (--packs, or $MUNICIPAL_PACKS)")
    return found[-1]


def pack_rows(layer_spec, level, packs, iso3):
    """(the open layer, the row numbers of country `iso3`) of a published pack's layer."""
    from placewise.packs import open_pack

    layer = open_pack(pack_path(packs, layer_spec["pack"]))[layer_spec.get("layer") or level]
    rows = np.flatnonzero(layer.column("country") == BY_ALPHA3[iso3].alpha2)
    return layer, rows


def shipped(packs, iso2):
    """The name of the published pack whose `admin2` layer has units of a country, or None."""
    doc = json.loads((Path(packs) / "index-v3.json").read_text(encoding="utf-8"))
    for name, entry in sorted(doc["packs"].items()):
        if "admin2" not in entry["layers"] or iso2 not in entry["covers"] or name.endswith("-sa"):
            continue
        if iso2 in _countries(pack_path(packs, name)):
            return name
    return None


@cache
def _countries(path):
    from placewise.packs import open_pack

    return frozenset(open_pack(path)["admin2"].column("country").tolist())
