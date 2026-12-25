"""The rows of Overture's places and addresses that say which town or postcode a point is in.

`places` and `addresses` read a country's rows of release RELEASE: only the columns needed, only the row
groups whose box touches the country's, only rows whose source the licence table admits
(packbuild.drawn.licences). Both give an evidence table (packbuild.drawn.evidence.SCHEMA).
"""

import json
import logging
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import licences
from .evidence import SCHEMA, ordered
from .remote import Ranges, column_ranges

log = logging.getLogger(__name__)

RELEASE = "2026-12-16.0"
BUCKET = "https://overturemaps-us-west-2.s3.amazonaws.com/"
GROUPS = 24  # row groups read at once
WORKERS = 4
_BOX = ("bbox.xmin", "bbox.ymin")
_SOURCE = tuple(f"sources.list.element.{c}" for c in ("property", "dataset", "license", "resource"))
_PLACE = tuple(f"addresses.list.element.{c}" for c in ("locality", "postcode", "region", "country"))
_ADDRESS = ("country", "postal_city", "postcode", "address_levels.list.element.value")


def files(theme, release=RELEASE):
    """[(url, size)] of the theme's parquet files, by name."""
    query = f"{BUCKET}?list-type=2&prefix=release/{release}/theme={theme}/"
    with urllib.request.urlopen(query, timeout=60) as answer:
        listing = answer.read().decode()
    found = re.findall(r"<Key>([^<]*\.parquet)</Key>.*?<Size>(\d+)", listing, re.S)
    return sorted((BUCKET + key, int(size)) for key, size in found)


def boxes(theme, cache_dir, release=RELEASE):
    """[(url, size, [[xmin, ymin, xmax, ymax] per row group])], kept as JSON between runs."""
    path = Path(cache_dir) / f"{theme}-{release}-boxes.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))

    def one(file):
        url, size = file
        meta = pq.ParquetFile(Ranges(url, size)).metadata
        return url, size, [_box(meta.row_group(g)) for g in range(meta.num_row_groups)]

    with ThreadPoolExecutor(WORKERS) as pool:
        out = list(pool.map(one, files(theme, release)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out), encoding="utf-8")
    return out


def _box(group):
    stats = {}
    for i in range(group.num_columns):
        chunk = group.column(i)
        if chunk.path_in_schema.startswith("bbox."):
            stats[chunk.path_in_schema[5:]] = chunk.statistics
    return [stats["xmin"].min, stats["ymin"].min, stats["xmax"].max, stats["ymax"].max]


def read(theme, country, box, cache_dir, release=RELEASE, also=frozenset()):
    """The evidence table of `country` (alpha-2) from `theme`, rows inside `box` (west, south, east,
    north), in a fixed order. `also`: see licences.usable."""
    make, columns = (_places, (*_PLACE, *_BOX, *_SOURCE)) if theme == "places" else (
        _addresses, (*_ADDRESS, *_BOX, *_SOURCE))  # fmt: skip
    west, south, east, north = box
    jobs = []
    for url, size, groups in boxes(theme, cache_dir, release):
        hit = [g for g, (x0, y0, x1, y1) in enumerate(groups)
               if x1 >= west and x0 <= east and y1 >= south and y0 <= north]  # fmt: skip
        if hit:
            jobs.append((url, size, hit))

    def one(job):
        url, size, hit = job
        source = Ranges(url, size)
        file = pq.ParquetFile(source)
        out = []
        for k in range(0, len(hit), GROUPS):
            part = hit[k : k + GROUPS]
            source.ahead([r for g in part for r in column_ranges(file.metadata, g, columns)])
            table = file.read_row_groups(part, columns=list(columns), use_threads=False)
            got = make(table.combine_chunks(), country, also)
            x, y = got["lon_e7"].to_numpy() / 1e7, got["lat_e7"].to_numpy() / 1e7
            got = got.filter(pa.array((x >= west) & (x <= east) & (y >= south) & (y <= north)))
            out.append(got)
        return pa.concat_tables(out)

    with ThreadPoolExecutor(WORKERS) as pool:
        parts = list(pool.map(one, jobs))
    table = pa.concat_tables(parts) if parts else SCHEMA.empty_table()
    log.info("%s %s: %d usable rows from %d files", theme, country, len(table), len(jobs))
    return ordered(table)


def _batch(column):
    column = column.combine_chunks() if isinstance(column, pa.ChunkedArray) else column
    return column.chunk(0) if isinstance(column, pa.ChunkedArray) else column


def _first(lists, field=None):
    """Each list's first element (its `field`), null for an empty list."""
    filled = pc.greater(pc.fill_null(pc.list_value_length(lists), 0), 0)
    at = pc.if_else(filled, lists.offsets.slice(0, len(lists)), None)
    values = lists.values if field is None else lists.values.field(field)
    return pc.take(values, at)


def _allowed(theme, table, also):
    """Per row, whether every source entry of its is admitted, and the row's own dataset."""
    lists = _batch(table["sources"])
    parent = pc.list_parent_indices(lists).to_numpy()
    entry = lists.flatten()
    names = [entry.field(f).fill_null("").to_pylist() for f in ("dataset", "license", "resource")]
    verdict = {key: licences.usable(theme, *key, also=also) for key in set(zip(*names, strict=True))}
    good = np.fromiter((verdict[k] for k in zip(*names, strict=True)), dtype=bool, count=len(parent))
    ok = np.ones(len(lists), dtype=bool)
    ok[parent[~good]] = False
    ok[pc.fill_null(pc.list_value_length(lists), 0).to_numpy(zero_copy_only=False) == 0] = False
    return ok, _first(lists, "dataset")


def _places(table, country, also):
    addresses = _batch(table["addresses"])
    here = pc.fill_null(pc.equal(_first(addresses, "country"), country), False)
    table = table.filter(here).combine_chunks()
    if not len(table):
        return SCHEMA.empty_table()
    addresses = _batch(table["addresses"])
    ok, dataset = _allowed("places", table, also)
    town = _first(addresses, "locality")
    return _evidence(
        table, ok, town, _first(addresses, "postcode"), _first(addresses, "region"), "place", dataset
    )


def _addresses(table, country, also):
    table = table.filter(pc.equal(table["country"], country)).combine_chunks()
    if not len(table):
        return SCHEMA.empty_table()
    ok, dataset = _allowed("addresses", table, also)
    levels = _batch(table["address_levels"])
    count = pc.fill_null(pc.list_value_length(levels), 0)
    last = pc.if_else(pc.greater(count, 0), pc.subtract(levels.offsets.slice(1), 1), None)
    deepest = pc.struct_field(pc.take(levels.values, last), "value")
    town = pc.coalesce(_batch(table["postal_city"]), deepest)
    first = _first(levels, "value")
    return _evidence(table, ok, town, _batch(table["postcode"]), first, "address", dataset)


def _evidence(table, ok, town, postcode, region, kind, dataset):
    box = _batch(table["bbox"])
    out = pa.table(
        {
            "lat_e7": _e7(box.field("ymin")),
            "lon_e7": _e7(box.field("xmin")),
            "town": pc.fill_null(town, ""),
            "postcode": pc.fill_null(postcode, ""),
            "region": pc.fill_null(region, ""),
            "kind": pa.repeat(kind, len(table)),
            "source": pc.fill_null(dataset, ""),
        }
    )
    return out.filter(pa.array(ok)).cast(SCHEMA)


def _e7(column):
    return pa.array(np.rint(column.to_numpy(zero_copy_only=False) * 1e7).astype(np.int32))
