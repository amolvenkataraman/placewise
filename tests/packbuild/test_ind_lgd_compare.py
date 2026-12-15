"""Comparing a data.gov.in (GODL) download of an LGD table with the mirror's report, once."""

import csv

import pytest
from ind_kit import write_lgd
from test_ind_sevenzip import LZMA2, NEW, OLD

from packbuild.ind import lgd
from packbuild.ind.lgd import compare as lgd_compare


def _rows(data):
    return lgd_compare.table_rows(data.encode() if isinstance(data, str) else data)


def _trimmed(path, columns):
    """The CSV at `path` with only `columns`, in its own order."""
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    keep = [i for i, h in enumerate(rows[0]) if h in columns]
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([r[i] for i in keep] for r in rows)


def test_the_columns_are_everything_the_build_reads(tmp_path):
    full = lgd.read(write_lgd(tmp_path / "full"))
    paths = write_lgd(tmp_path / "trimmed")
    for table, path in paths.items():
        _trimmed(path, lgd.COLUMNS[table])
    assert lgd.read(paths) == full


MIRROR = "S.No.,State Code,District Code,District Name(In English),Census 2001 Code,Census 2011 Code\n" \
         "1,29,572,Bengaluru Urban,0,572\n2,27,482,Mumbai,0,482\n"  # fmt: skip


def test_identical_whatever_the_header_spelling_order_and_padding():
    godl = "﻿state_code,district_code, district_name_in_english ,census_2011_code\n" \
           "27,482,  Mumbai ,482\n29,572,Bengaluru Urban,572\n"  # fmt: skip
    rename = {"district_name_in_english": "District Name(In English)"}
    result = lgd_compare.compare("districts", _rows(godl), _rows(MIRROR), rename=rename)
    assert result.identical and (result.godl_rows, result.mirror_rows) == (2, 2)
    assert "IDENTICAL" in result.report()


def test_differences_are_counted_and_shown():
    godl = MIRROR.replace("Bengaluru Urban", "Bangalore Urban") + "3,7,77,New Delhi,0,0\n"
    result = lgd_compare.compare("districts", _rows(godl), _rows(MIRROR))
    assert not result.identical
    assert result.only_godl == {("29", "572", "Bangalore Urban", "572"): 1, ("7", "77", "New Delhi", "0"): 1}
    assert result.only_mirror == {("29", "572", "Bengaluru Urban", "572"): 1}
    assert "only in GODL: 2 rows" in result.report() and "only in the mirror: 1 rows" in result.report()


def test_duplicate_rows_count():  # the village table: one row per village, the build counts them
    mirror = "District Code,SubDistrict Code,Pincode\n39,6201,194101\n39,6201,194101\n"
    godl = "District Code,SubDistrict Code,Pincode\n39,6201,194101\n"
    result = lgd_compare.compare("pincode_villages", _rows(godl), _rows(mirror))
    assert result.only_mirror == {("39", "6201", "194101"): 1} and not result.only_godl


def test_local_bodies_are_cut_to_the_mirror_s_urban_types():
    head = (
        "State Code,Local Body Code,Local Body Name (In English),Local Body Name (In Local),"
        "Localbody Type Code,Census 2011 Code\n"
    )
    mirror = head + "27,251488,Greater Mumbai,मोठे मुंबई,4,802794\n"
    godl = mirror + "27,100001,Some Gram Panchayat,x,3,0\n"
    result = lgd_compare.compare("urban_local_bodies", _rows(godl), _rows(mirror))
    assert result.identical and result.dropped == 1


def test_a_missing_column_is_named():
    with pytest.raises(ValueError, match="GODL file lacks District Name"):
        lgd_compare.compare(
            "districts", _rows("State Code,District Code,Census 2011 Code\n1,2,3\n"), _rows(MIRROR)
        )


def test_the_mirror_day_is_chosen_from_the_monthly_archive(tmp_path):
    path = tmp_path / "t.7z"
    path.write_bytes(LZMA2)
    assert lgd_compare.mirror_bytes(path) == NEW
    assert lgd_compare.mirror_bytes(path, day="01Oct2026") == OLD
    with pytest.raises(ValueError, match="0 daily files of 05Oct2026"):
        lgd_compare.mirror_bytes(path, day="05Oct2026")


def test_the_command_exits_0_only_when_identical(tmp_path, capsys):
    mirror, godl = tmp_path / "m.csv", tmp_path / "g.csv"
    mirror.write_text(MIRROR, encoding="utf-8")
    godl.write_text(MIRROR, encoding="utf-8")
    assert lgd_compare.main(["districts", str(godl), str(mirror)]) == 0
    godl.write_text(MIRROR.replace("Mumbai", "Bombay"), encoding="utf-8")
    assert lgd_compare.main(["districts", str(godl), str(mirror)]) == 1
    assert "DIFFERENT" in capsys.readouterr().out
