"""Compare once: is a data.gov.in download of an LGD table the same data as the mirror's report?

The build reads LGD's daily reports from a community mirror of lgdirectory.gov.in, whose own terms
the licence gate refuses; GODL covers the same tables as the Ministry of Panchayati Raj publishes
them on data.gov.in. Option A's compare-once variant (placewise-data
research/sources/lgd-directory.md): if a data.gov.in (GODL) CSV of a table holds exactly the rows
the mirror's report of the same day holds, over every column the build reads (lgd.COLUMNS), the
mirror's bytes carry data the provider published under GODL.

    python -m packbuild.ind.lgd.compare TABLE GODL.csv MIRROR.7z [--day 01Dec2026] [--rename A=B]

TABLE is one of lgd.TABLES; MIRROR is the mirror's monthly 7z (the member of `--day`, else the
newest) or one of its CSVs. Headers are matched ignoring case, spaces and punctuation
("Sub-district Code" = "SubDistrict Code" = "subdistrict_code"); `--rename` maps any other spelling
of the GODL file's headers to LGD's. Rows are compared as multisets of the columns lgd.read takes,
trimmed as lgd.read trims them. data.gov.in's "Local Bodies" also lists panchayats: compared with
`urban_local_bodies`, only its rows whose local body type code the mirror's table has are kept.
Exit status 0 when identical, 1 when not.
"""

import argparse
import csv
import io
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ...sources.ind._common import text
from .. import lgd
from . import sevenzip

TYPE_CODE = "Localbody Type Code"  # filters data.gov.in's "Local Bodies" to the mirror's ULB types
EXAMPLES = 10


@dataclass
class Comparison:
    table: str
    columns: tuple
    godl_rows: int
    mirror_rows: int
    only_godl: Counter  # row (tuple of `columns`) -> times it is in the GODL file and not the mirror
    only_mirror: Counter
    dropped: int = 0  # GODL rows of other local body types (urban_local_bodies only)

    @property
    def identical(self):
        return not self.only_godl and not self.only_mirror

    def report(self, examples=EXAMPLES):
        verdict = "IDENTICAL" if self.identical else "DIFFERENT"
        lines = [
            f"{self.table}: {verdict} over {', '.join(self.columns)}",
            f"  rows: GODL {self.godl_rows:,}, mirror {self.mirror_rows:,}"
            + (f" ({self.dropped:,} GODL rows of other local body types left out)" if self.dropped else ""),
        ]
        for label, diff in (("only in GODL", self.only_godl), ("only in the mirror", self.only_mirror)):
            if diff:
                lines.append(f"  {label}: {sum(diff.values()):,} rows, e.g.")
                lines += [f"    {n} x {row}" for row, n in sorted(diff.items())[:examples]]
        return "\n".join(lines)


def compare(table, godl_rows, mirror_rows, rename=None):
    """Comparison of two row sources (each an iterable of header-to-value dicts, as `table_rows`
    yields them) over lgd.COLUMNS[table]."""
    if table not in lgd.COLUMNS:
        raise ValueError(f"no LGD table {table!r} (lgd.TABLES: {', '.join(lgd.TABLES)})")
    columns = lgd.COLUMNS[table]
    mirror_rows = list(mirror_rows)
    godl_rows = [_renamed(r, rename) for r in godl_rows]
    for name, found in (("mirror", mirror_rows), ("GODL", godl_rows)):
        if found:
            missing = [c for c in columns if _key(c) not in found[0]]
            if missing:
                raise ValueError(
                    f"{table}: the {name} file lacks {', '.join(missing)} (its headers: "
                    f"{', '.join(found[0].headers)}); map them with --rename"
                )
    dropped = 0
    if table == "urban_local_bodies" and godl_rows and _key(TYPE_CODE) in godl_rows[0]:
        types = {r.get(_key(TYPE_CODE)) for r in mirror_rows}
        kept = [r for r in godl_rows if r[_key(TYPE_CODE)] in types]
        dropped, godl_rows = len(godl_rows) - len(kept), kept
    godl = Counter(tuple(r[_key(c)] for c in columns) for r in godl_rows)
    mirror = Counter(tuple(r[_key(c)] for c in columns) for r in mirror_rows)
    return Comparison(table, columns, len(godl_rows), len(mirror_rows), godl - mirror, mirror - godl, dropped)


class _Row(dict):
    """A CSV row keyed by normalised header; `headers` keeps the file's own spelling."""

    headers = ()


def _key(header):
    return re.sub(r"[^a-z0-9]", "", header.lower())


def _renamed(row, rename):
    if not rename:
        return row
    keys = {_key(o): new for o, new in rename.items()}
    out = _Row({(_key(keys[k]) if k in keys else k): v for k, v in row.items()})
    out.headers = row.headers
    return out


def table_rows(data):
    """Rows of CSV bytes (UTF-8, with or without a BOM), values trimmed as lgd.read trims them."""
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    header = [h.strip() for h in next(reader, [])]
    keys = [_key(h) for h in header]
    for values in reader:
        if values:
            row = _Row({k: text(v) for k, v in zip(keys, values, strict=False)})
            row.headers = header
            yield row


def mirror_bytes(path, day=None):
    """The CSV bytes of a mirror file: a CSV as it is, a monthly 7z's member of `day` ("01Dec2026",
    LGD's daily file names) or else its newest."""
    path = Path(path)
    if path.suffix != ".7z":
        return path.read_bytes()
    if day:
        names = [m.name for m in sevenzip.members(path) if f".{day}." in m.name]
        if len(names) != 1:
            raise ValueError(f"{path.name} has {len(names)} daily files of {day}, not one")
        (name,) = names
    else:
        name = sevenzip.newest(path)
    return sevenzip.read(path, name)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="python -m packbuild.ind.lgd.compare", description=__doc__.split("\n\n")[0]
    )
    p.add_argument("table", choices=lgd.TABLES)
    p.add_argument("godl", type=Path, help="the data.gov.in CSV")
    p.add_argument("mirror", type=Path, help="the mirror's monthly 7z, or a CSV from it")
    p.add_argument(
        "--day", help='the mirror\'s daily file to compare, e.g. "01Dec2026" (default: the newest)'
    )
    p.add_argument(
        "--rename", action="append", default=[], metavar="GODL=LGD", help="a GODL header's LGD name"
    )
    a = p.parse_args(argv)
    rename = dict(r.split("=", 1) for r in a.rename)
    result = compare(
        a.table, table_rows(a.godl.read_bytes()), table_rows(mirror_bytes(a.mirror, a.day)), rename=rename
    )
    print(result.report())
    return 0 if result.identical else 1


if __name__ == "__main__":
    sys.exit(main())
