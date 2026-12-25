"""packbuild.municipal_borders.read.members: a file out of an archive, and units joined from pieces."""

import zipfile

import numpy as np
import pytest

from packbuild.municipal_borders import record as rec
from packbuild.municipal_borders.read import members
from packbuild.municipal_borders.read.files import Table


def square(x, y, w=0.1, h=0.1):
    return [np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)])]


def area(poly):
    x, y = poly[0].T
    return abs((x[:-1] * y[1:] - x[1:] * y[:-1]).sum()) / 2


def test_pieces_of_one_unit_become_one_outline():
    pytest.importorskip("shapely")
    table = Table(
        {"town": ["a", "b", "a", ""], "name": ["A", "B", "A", "sea"]},
        [[square(0, 50)], [square(0.2, 50)], [square(0.1, 50)], [square(0.3, 50)]],
    )
    out = members.join(table, "town")
    assert out.columns == {"town": ["a", "b"], "name": ["A", "B"]}
    assert [len(p) for p in out.polys] == [1, 1]
    assert area(out.polys[0][0]) == pytest.approx(0.02)


def test_a_seam_between_pieces_is_filled_and_a_lake_is_not():
    pytest.importorskip("shapely")
    ring = np.array([(0, 50), (0.3, 50), (0.3, 50.3), (0, 50.3), (0, 50)])
    seam, lake = square(0.05, 50.05, 0.1, 0.0001)[0], square(0.05, 50.1)[0]
    out = members.join(Table({"town": ["a"]}, [[[ring, seam, lake]]]), "town")
    assert len(out.polys[0][0]) == 2


def test_pieces_that_overlap_are_refused():
    pytest.importorskip("shapely")
    with pytest.raises(rec.RecordError, match="overlap"):
        members.join(Table({"town": ["a", "a"]}, [[square(0, 50)], [square(0.05, 50)]]), "town")


def test_a_member_is_unpacked_once(tmp_path):
    path = tmp_path / "0123.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("folder/towns.gpkg", b"bytes")
    out = members.extract(path, "folder/towns.gpkg")
    assert out.name == "0123-towns.gpkg" and out.read_bytes() == b"bytes"
    assert members.extract(path, "folder/towns.gpkg") == out
    with pytest.raises(rec.RecordError, match="no member"):
        members.extract(path, "other.gpkg")
    assert not list(tmp_path.glob("*.part"))
