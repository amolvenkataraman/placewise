"""Australia's protected areas (packbuild.sources.parks.capad): which rows are kept, their names, and
their outlines whichever way the file winds its rings."""

import pytest
from gpkg_kit import wkb_multipolygon

from packbuild.sources.parks import capad
from placewise.constants.parks import NATIONAL, REGIONAL, STATE
from placewise.geo.shapes import contains

pa = pytest.importorskip("pyarrow")

BIG = [(130.0, -13.0), (131.0, -13.0), (131.0, -12.0), (130.0, -12.0), (130.0, -13.0)]
HOLE = [(130.4, -12.6), (130.4, -12.4), (130.6, -12.4), (130.6, -12.6), (130.4, -12.6)]
ISLET = [(133.0, -12.1), (133.1, -12.1), (133.1, -12.0), (133.0, -12.0), (133.0, -12.1)]


def row(**more):
    base = {"PA_ID": "NT_1", "NAME": "Kakadu", "TYPE": "National Park", "GOVERNANCE": "G"}
    return {**base, "STATE": "NT", "GIS_AREA": 10_000.0, **more}


def write(path, *rows, polygons=((BIG, HOLE), (ISLET,))):
    import pyarrow.parquet as pq

    columns = {f: [r[f] for r in rows] for f in capad.FIELDS}
    pq.write_table(pa.table({**columns, "geometry": [wkb_multipolygon(polygons)] * len(rows)}), path)
    return path


@pytest.mark.parametrize("wound", ["as OGC writes", "as Esri writes"])
def test_a_park_with_a_hole_and_an_island_keeps_both(tmp_path, wound):
    # Kakadu, Royal and the Blue Mountains answered nothing: a shell wound the OGC way was read as a hole
    step = 1 if wound == "as OGC writes" else -1
    polygons = ((BIG[::step], HOLE[::step]), (ISLET[::step],))
    (park,) = capad.parks([write(tmp_path / "nt.parquet", row(), polygons=polygons)])
    rings = [ring for outline in park.feature.outlines for ring in outline.rings]
    assert contains(rings, -12.8, 130.2) and contains(rings, -12.05, 133.05)
    assert not contains(rings, -12.5, 130.5)
    assert park.area_km2 == pytest.approx(12_080 * 0.96 + 121, rel=0.01)


@pytest.mark.parametrize(
    ("changes", "tier"),
    [({}, NATIONAL), ({"GOVERNANCE": "J"}, NATIONAL),
     ({"GOVERNANCE": "P"}, None), ({"GOVERNANCE": "C"}, None),  # private, Indigenous
     ({"TYPE": "Indigenous Protected Area"}, None), ({"NAME": None}, None),
     ({"TYPE": "State Conservation Area"}, STATE), ({"TYPE": "Nature Reserve"}, REGIONAL),
     ({"TYPE": "Marine Park", "STATE": "COM"}, NATIONAL),  # the Great Barrier Reef
     ({"TYPE": "Marine Park", "STATE": "NSW"}, STATE)],
)  # fmt: skip
def test_what_is_kept(changes, tier):
    kept = capad.keep(row(**changes))
    assert (kept and kept[0]) == tier


def test_a_small_reserve_is_left_out_and_a_small_national_park_is_not(tmp_path):
    rows = [row(PA_ID="A", GIS_AREA=50.0), row(PA_ID="B", TYPE="Nature Reserve", GIS_AREA=50.0)]
    assert [r.park for r in capad.parks([write(tmp_path / "x.parquet", *rows)])] == ["capad:A"]


@pytest.mark.parametrize(
    ("name", "called", "aliases"),
    [("Kakadu", "Kakadu National Park", ("Kakadu",)),
     ("Lane Cove  National Park", "Lane Cove National Park", ())],
)  # fmt: skip
def test_a_park_is_called_by_its_name_and_type(name, called, aliases):
    assert capad.named(name, "National Park") == (called, aliases)
