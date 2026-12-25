"""One file out of a publisher's archive (a record's `member`), and units joined from smaller ones
(`join`): the statistical sectors of a commune, the parishes of a town."""

import math
import os
import shutil
import zipfile
from pathlib import Path

import numpy as np

from ...ind.lgd import sevenzip
from .. import record as rec

E7 = 1e7
THIN_M = 60.0  # as geometry.THIN_M: a narrower hole is a seam between two pieces, not a lake
LOST = 0.005  # the share of its pieces' ground a joined unit may differ by
_M_PER_E7 = 6_371_008.8 * math.pi / 180 / E7


def extract(archive, member):
    """The path of `member` of a zip or 7z archive, unpacked once beside it."""
    archive = Path(archive)
    target = archive.with_name(f"{archive.name.partition('.')[0]}-{member.rsplit('/', 1)[-1]}")
    if target.exists():
        return target
    tmp = target.with_name(f"{target.name}.{os.getpid()}.part")
    try:
        if archive.suffix == ".7z":
            tmp.write_bytes(sevenzip.read(archive, member))
        else:
            with zipfile.ZipFile(archive) as z, z.open(member) as src, open(tmp, "wb") as out:
                shutil.copyfileobj(src, out)
    except KeyError:
        tmp.unlink(missing_ok=True)
        raise rec.RecordError(f"{archive.name} has no member {member}") from None
    tmp.replace(target)
    return target


def join(table, column):
    """The Table with the rows of one `column` value as one row: their outlines joined (shared
    vertices stay shared), the other columns from the first of them. Rows without a value go."""
    import shapely

    groups = {}
    for k, value in enumerate(table.columns[column]):
        if value:
            groups.setdefault(value, []).append(k)
    columns = {c: [v[rows[0]] for rows in groups.values()] for c, v in table.columns.items()}
    polys = []
    for value, rows in groups.items():
        shapes = [_shape(p) for k in rows for p in table.polys[k]]
        whole = shapely.set_precision(shapely.union_all(shapes), 1.0)
        parts = _polygons(whole)
        given = sum(s.area for s in shapes)
        if not parts or abs(sum(p.area for p in parts) - given) > LOST * given:
            raise rec.RecordError(f"{column} {value}: its pieces overlap, or their outlines are broken")
        polys.append([_rings(p) for p in parts])
    return type(table)(columns, polys)


def _shape(poly):
    import shapely

    rings = [np.round(np.asarray(r, dtype=np.float64) * E7) for r in poly if len(r) >= 4]
    return shapely.make_valid(shapely.Polygon(rings[0], rings[1:])) if rings else shapely.Polygon()


def _polygons(shape):
    if shape.geom_type == "Polygon":
        return [shape] if shape.area else []
    return [p for part in getattr(shape, "geoms", ()) for p in _polygons(part)]


def _rings(poly):
    keep = [poly.exterior, *(r for r in poly.interiors if not _seam(np.asarray(r.coords)))]
    return [np.asarray(r.coords) / E7 for r in keep]


def _seam(xy):
    squeeze = math.cos(math.radians(float(xy[:, 1].mean()) / E7))
    x, y = (xy[:, 0] - xy[0, 0]) * squeeze * _M_PER_E7, (xy[:, 1] - xy[0, 1]) * _M_PER_E7
    area = abs(float((x[:-1] * y[1:] - x[1:] * y[:-1]).sum())) / 2
    return 2 * area < THIN_M * float(np.hypot(np.diff(x), np.diff(y)).sum())
