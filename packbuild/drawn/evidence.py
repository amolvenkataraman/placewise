"""Evidence: points that name the town or the postcode they are in.

One parquet file per country, one row per point (SCHEMA), sorted, so that the same rows always give the
same bytes and the same drawing whatever order they were read in.

| Column | |
|---|---|
| `lat_e7`, `lon_e7` | the point, degrees x 10^7 |
| `town`, `postcode`, `region` | the texts as the source writes them, "" where it has none |
| `kind` | `address` or `place` |
| `source` | the dataset the row came from (packbuild.drawn.licences) |
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

SCHEMA = pa.schema(
    [
        ("lat_e7", pa.int32()),
        ("lon_e7", pa.int32()),
        ("town", pa.string()),
        ("postcode", pa.string()),
        ("region", pa.string()),
        ("kind", pa.string()),
        ("source", pa.string()),
    ]
)


def ordered(table):
    """`table` in SCHEMA's columns, sorted by every one of them: no order of reading survives."""
    table = table.select(SCHEMA.names).cast(SCHEMA)
    return table.sort_by([(name, "ascending") for name in SCHEMA.names]).combine_chunks()


def write(path, table):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(ordered(table), path, compression="zstd", use_dictionary=True)
    return Path(path)


def read(paths, column):
    """(lat, lon, texts) of evidence files: degrees, and `column` ("town" or "postcode") as Texts. Rows
    without a text are left out; the order depends on the rows alone. Files with `lat`, `lon` in degrees
    and the town as `city` read the same."""
    parts = []
    for path in paths:
        file = pq.ParquetFile(path)
        there = file.schema_arrow.names
        if column == "town" and column not in there:
            column = "city"
        if column in there:
            table = file.read(
                columns=["lat_e7", "lon_e7", column] if "lat_e7" in there else ["lat", "lon", column]
            )
            table = table.filter(pc.not_equal(pc.fill_null(table[column], ""), ""))
            parts.append(
                pa.table([_e7(table[0]), _e7(table[1]), table[2]], names=["lat_e7", "lon_e7", "text"])
            )
    if not parts:
        raise ValueError(f"no evidence file has a {column} column")
    table = pa.concat_tables(parts)
    lat, lon = table["lat_e7"].to_numpy(), table["lon_e7"].to_numpy()
    texts = encode(table["text"])
    order = np.lexsort((texts.codes, lon, lat))
    return lat[order] / 1e7, lon[order] / 1e7, Texts(texts.codes[order], texts.table)


def _e7(column):
    if pa.types.is_integer(column.type):
        return column
    return pa.array(np.rint(column.to_numpy() * 1e7).astype(np.int32))


@dataclass
class Texts:
    """Texts by number: `codes` per row into `table`, the distinct texts in order."""

    codes: np.ndarray
    table: list


def encode(texts):
    """The Texts of a pyarrow column or a list."""
    if isinstance(texts, Texts):
        return texts
    column = texts if isinstance(texts, pa.ChunkedArray) else pa.chunked_array([pa.array(texts, pa.string())])
    column = column.combine_chunks()
    column = column.chunk(0) if isinstance(column, pa.ChunkedArray) else column
    column = column.dictionary_encode()
    names = column.dictionary.to_pylist()
    table = sorted(names)
    at = {t: i for i, t in enumerate(table)}
    return Texts(np.array([at[t] for t in names], dtype=np.int64)[column.indices.to_numpy()], table)


def respell(texts, change):
    """The Texts with each distinct text put through `change`."""
    texts = encode(texts)
    new = encode([change(t) for t in texts.table])
    return Texts(new.codes[texts.codes], new.table)
