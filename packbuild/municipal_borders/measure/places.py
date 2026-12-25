"""What people write as their town: the locality of Overture's places (theme=places), for checking a
country's borders while they are being prepared. Never an input of a pack, and never the hidden test
set the accuracy score comes from.

`fetch` reads the few columns needed of every place once (about 1 GB of 13 GB) and keeps one file
per country in the cache, `overture-places-<release>/<ISO2>/part-NN.parquet`: `lon`, `lat` (e7
int32), `locality`, `confidence`, `dataset`. `load` gives a country's rows.
"""

import functools
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
RELEASE = "2026-12-16.0"
BUCKET = f"overturemaps-us-west-2/release/{RELEASE}/theme=places/type=place/"
REGION = "us-west-2"
COLUMNS = (
    "bbox.xmin",
    "bbox.ymin",
    "confidence",
    "addresses.list.element.locality",
    "addresses.list.element.country",
    "sources.list.element.dataset",
)
SKIP = frozenset(("US", "CA"))  # their packs have official places already
THREADS = 16


def folder(cache):
    return Path(cache) / f"overture-places-{RELEASE}"


def s3():
    import pyarrow.fs as fs

    return fs.S3FileSystem(anonymous=True, region=REGION)


def _first(column, name=None):
    """The first element of each row's list (null for none), or its field `name`."""
    import pyarrow.compute as pc

    column = column.combine_chunks()
    n = pc.fill_null(pc.list_value_length(column), 0)
    at = pc.if_else(pc.greater(n, 0), column.offsets.slice(0, len(column)), None)
    values = column.values.field(name) if name else column.values.field("dataset")
    return values.take(at)


def _group(path, metadata, index):
    """One row group's places with a locality, as a table with their country."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    f = pq.ParquetFile(s3().open_input_file(path), metadata=metadata, pre_buffer=True)
    t = f.read_row_group(index, columns=list(COLUMNS), use_threads=False)
    bbox = t.column("bbox").combine_chunks()
    e7 = [pc.cast(pc.round(pc.multiply(bbox.field(f), 1e7)), pa.int32()) for f in ("xmin", "ymin")]
    out = pa.table(
        {
            "lon": e7[0],
            "lat": e7[1],
            "locality": _first(t.column("addresses"), "locality"),
            "confidence": pc.cast(t.column("confidence"), pa.float32()),
            "dataset": _first(t.column("sources"), "dataset"),
            "country": _first(t.column("addresses"), "country"),
        }
    )
    return out.filter(pc.and_(pc.is_valid(out["locality"]), pc.is_valid(out["country"])))


def fetch(cache, threads=THREADS):
    """Fill the cache; files already read are skipped (a `.done` mark each)."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.fs as fs
    import pyarrow.parquet as pq

    out = folder(cache)
    out.mkdir(parents=True, exist_ok=True)
    paths = sorted(f.path for f in s3().get_file_info(fs.FileSelector(BUCKET)))
    for k, path in enumerate(paths):
        done = out / f"part-{k:02d}.done"
        if done.exists():
            continue
        meta = pq.read_metadata(path, filesystem=s3())
        with ThreadPoolExecutor(threads) as pool:
            read = functools.partial(_group, path, meta)
            table = pa.concat_tables(pool.map(read, range(meta.num_row_groups)))
        for code in sorted(set(table["country"].to_pylist()) - SKIP):
            part = table.filter(pc.equal(table["country"], code)).drop_columns(["country"])
            target = out / code / f"part-{k:02d}.parquet"
            target.parent.mkdir(exist_ok=True)
            pq.write_table(part, target, compression="zstd")
        done.touch()
        log.info("places: file %d of %d, %d rows", k + 1, len(paths), table.num_rows)
    return out


def load(cache, iso2, limit=200_000, min_confidence=0.5, seed=0):
    """(lat, lon, locality) of a country's places: at least `min_confidence`, at most `limit`, drawn
    at random with a fixed seed. Empty arrays when the cache has none."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    out = folder(cache)
    files = sorted(f for f in (out / iso2).glob("part-*.parquet") if (out / f"{f.stem}.done").exists())
    if not files:
        return np.zeros(0), np.zeros(0), np.zeros(0, dtype=object)
    t = pa.concat_tables([pq.read_table(f) for f in files])
    t = t.filter(pc.greater_equal(t["confidence"], min_confidence))
    if t.num_rows > limit:
        keep = np.sort(np.random.default_rng(seed).choice(t.num_rows, limit, replace=False))
        t = t.take(pa.array(keep))
    lat, lon = (t[c].to_numpy() / 1e7 for c in ("lat", "lon"))
    return lat, lon, np.array(t["locality"].to_pylist(), dtype=object)
