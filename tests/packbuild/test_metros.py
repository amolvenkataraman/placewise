"""packbuild.metros: which modelled metro areas ship and what they are called, and the official lists.
Each naming case is a wrong name GHS-FUA's own file or an earlier rule gave."""

import numpy as np
import pytest
from gpkg_kit import gp_blob, wkb_multipolygon, write_gpkg

from packbuild.metros import fua, official, terms
from packbuild.municipal_borders.naming.names import key
from placewise.model import Feature, Outline

SQUARE = [(0, 0), (0, 3000), (3000, 3000), (3000, 0), (0, 0)]


def places(*rows):
    """Cities from (name, names besides it, feature code, people), at one point of country XA, or the
    country given fifth."""
    rows = [(*r, "XA")[:5] for r in rows]
    n = len(rows)
    return fua.Cities(
        ids=[f"geonames:{i}" for i in range(n)],
        keys=[{key(t) for t in (r[0], *r[1])} for r in rows],
        country=np.array([r[4] for r in rows]),
        kind=np.array([r[2] for r in rows]),
        people=np.array([r[3] for r in rows], dtype=np.float64),
        lat=np.zeros(n),
        lon=np.zeros(n),
    )


def chosen(named, *rows):
    i = fua.choose(range(len(rows)), named, places(*rows))
    return rows[i][0] if i >= 0 else None


@pytest.mark.parametrize(
    ("named", "rows", "name"),
    [
        # the file names a far city: the area's own biggest place does
        ("Singapore", [("Johor Bahru", (), "PPLA", 858_118), ("Skudai", (), "PPL", 210_000)], "Johor Bahru"),
        ("Guangzhou", [("Shenzhen", (), "PPLA2", 17_494_398)], "Shenzhen"),
        # the file is right, GeoNames has a bigger suburb
        ("Guadalajara", [("Zapopan", (), "PPLA2", 1_476_491), ("Guadalajara", (), "PPLA", 1_385_629)],
         "Guadalajara"),
        ("Osaka [Kyoto]", [("Sakai", (), "PPLA2", 1_600_000), ("Osaka", (), "PPLA", 2_592_413)], "Osaka"),
        # found by another name of the place
        ("Cologne", [("Köln", ("Cologne",), "PPLA2", 963_395)], "Köln"),
        # a capital, though a suburb is bigger; but not New Delhi, a small part of Delhi
        ("Ceilândia", [("Ceilândia", (), "PPL", 2_300_000), ("Brasília", (), "PPLC", 2_207_718)], "Brasília"),
        ("Kuwait City", [("Al Aḩmadī", (), "PPLA", 637_411), ("Kuwait City", (), "PPLC", 60_064)],
         "Kuwait City"),
        ("Delhi [New Delhi]", [("Delhi", (), "PPLA", 10_927_986), ("New Delhi", (), "PPLC", 317_797)],
         "Delhi"),
        # a state's seat nearly as big as the place the file names; not one well below it
        ("Vila Velha", [("Vila Velha", (), "PPL", 394_930), ("Vitória", (), "PPLA", 312_656)], "Vitória"),
        ("Vung Tau", [("Vũng Tàu", (), "PPLA2", 209_683), ("Bà Rịa", (), "PPLA", 122_424)], "Vũng Tàu"),
        # farmed land without a city, and one whose suburbs are other towns
        ("Kuchai Kot", [("Kuchāikot", (), "PPL", 9_000)], None),
        ("Lens", [("Lens", (), "PPL", 32_663), ("Liévin", (), "PPL", 33_000)], "Lens"),
        # China: the subdistrict a city's government sits in isn't what the city is called
        ("Kaiping", [("Changsha", (), "PPLA3", 688_242, "CN")], None),
        ("Guangzhou", [("Dongguan", (), "PPLA2", 9_644_871, "CN")], "Dongguan"),
    ],
)  # fmt: skip
def test_the_city_that_names_an_area(named, rows, name):
    assert chosen(named, *rows) == name


def test_cells_of_an_outline_with_a_hole():
    hole = [(1000, 1000), (2000, 1000), (2000, 2000), (1000, 2000), (1000, 1000)]
    cells = set(fua.grid_cells([np.array(SQUARE, float), np.array(hole, float)]))
    assert cells == {(x, y) for x in range(3) for y in range(3)} - {(1, 1)}


def test_reading_leaves_out_small_areas_and_countries_with_their_own(tmp_path):
    blob = gp_blob(wkb_multipolygon([[SQUARE]]), 54009)
    rows = [(1, "A", "XAA", 300_000.4, blob), (2, "B", "XAA", 249_999.0, blob),
            (3, "C", "USA", 9e6, blob), (4, "D", "XKO", 4e5, blob)]  # fmt: skip
    path = write_gpkg(tmp_path / "f.gpkg", fua.TABLE, ("eFUA_ID", "eFUA_name", "Cntry_ISO", "FUA_p_2015"),
                      rows, srs_id=54009)  # fmt: skip
    areas = fua.read(path, {"XAA": "XA", "USA": "US"})
    assert [(a.number, a.country, a.people) for a in areas] == [(1, "XA", 300_000), (4, "XK", 400_000)]
    with pytest.raises(ValueError, match="unknown country 'XAA'"):
        fua.read(path, {"USA": "US"})


def test_names_in_each_language():
    names = dict(terms.names({"en": "Istanbul", "tr": "İstanbul", "es-MX": "Estambul", "ja": "東京都",
                              "zh-Hans": "广州市", "xx": "Ist"}))  # fmt: skip
    assert names == {
        "en": "Istanbul metro area",
        "tr": "İstanbul (metropol alanı)",
        "es-MX": "Estambul (área metropolitana)",
        "ja": "東京都市圏",
        "zh-Hans": "广州都市圈",
    }
    assert dict(terms.names({"ja": "京都市"}))["ja"] == "京都都市圏"


def metro(ident, members, **more):
    return {"id": ident, "name": f"Zona de {ident}", "short_name": ident, "type": "zona",
            "members": members, "not_drawn": [], **more}  # fmt: skip


def listing(*metros):
    return {"country": "XA", "status": "draft", "language": "es", "source": "s", "year": "2020",
            "definition": "d", "units": ["xaa/admin2"], "complete": True, "metros": list(metros)}  # fmt: skip


def test_a_list_is_checked():
    official.check(listing(metro("a", ["u1"], counted=1), metro("b", ["u2"])), "x.json")
    for doc, says in (
        (listing(metro("a", ["u1"]), metro("b", ["u1"])), "u1 is in a and b"),
        (listing(metro("a", ["u1"]), metro("a", ["u2"])), "listed twice"),
        # BPS counts 13 units in Jabodetabek; a draft had the Thousand Islands as a fourteenth
        (listing(metro("a", ["u1", "u2"], counted=1)), "a has 2 members, its source counts 1"),
        (listing(metro("a", [])), "members"),
        ({**listing(), "status": "final"}, "status one of"),
    ):
        with pytest.raises(official.ListError, match=says):
            official.check(doc, "x.json")


BOXES = {"u1": [(0, 0), (1, 0), (1, 1), (0, 1)], "u2": [(0, 1), (1, 1), (1, 2), (0, 2)]}


class Units:
    """Two units side by side."""

    fields, sources = {"id": "str"}, ("borders",)

    def column(self, _):
        return list(BOXES)

    def feature(self, i):
        return Feature((Outline((tuple(BOXES[list(BOXES)[i]]),)),))


def test_a_union_has_no_inner_border_and_no_missing_member():
    ((one,), sources) = official.draw(listing(metro("a", ["u1", "u2"])), lambda name: Units())
    assert sources == {"borders"}  # the pack credits whoever drew the units
    assert len(one.feature.outlines) == 1 and len(one.feature.outlines[0].rings) == 1
    assert one.feature.outlines[0].contains(0.5, 1.5) and one.feature.outlines[0].contains(0.5, 0.5)
    with pytest.raises(official.ListError, match="no unit u9 in xaa/admin2"):
        official.draw(listing(metro("a", ["u1", "u9"])), lambda name: Units())


def test_slivers_between_members_arefilled_and_real_holes_kept():
    def box(size):
        return ((0.5, 0.5), (0.5 + size, 0.5), (0.5 + size, 0.5 + size), (0.5, 0.5 + size))

    shell = ((0, 0), (0, 1), (1, 1), (1, 0))
    drawn = official.filled(Feature((Outline((shell, box(0.001), box(0.1))),), {}, "a"))
    assert drawn.outlines[0].rings == Outline((shell, box(0.1))).rings


def test_an_overlap_of_members_is_no_hole_and_an_islet_stays():
    def box(at, size):
        return ((at, at), (at, at + size), (at + size, at + size), (at + size, at))

    lake = tuple(reversed(box(0.5, 0.2)))
    parts = [(box(0, 1), lake), (box(0.3, 0.001),), (box(0.6, 0.001),), (box(3, 0.001),)]
    drawn = official.filled(Feature(tuple(Outline(p) for p in parts), {}, "a"))
    # the overlap at 0.3 goes; an islet in the lake and one at sea are members' own land
    assert [o.rings[0][0] for o in drawn.outlines] == [(0, 0), (0.6, 0.6), (3, 3)]


def test_an_official_area_is_linked_by_the_name_its_city_shows():
    found = places(("Mexico City", (), "PPLC", 9_000_000), ("Elsewhere", (), "PPL", 100_000))
    found.lat[:], found.lon[:] = 0.5, 0.5
    ((one,), _) = official.draw(listing(metro("Ciudad de México", ["u1"])), lambda name: Units())
    official.link(
        [one], found, lambda rows: [("XA", {"es": "Ciudad de México" if r == 0 else "x"}) for r in rows]
    )
    assert one.city == 0


def test_a_modelled_area_goes_where_an_official_one_holds_its_city():
    """A law makes some of a country's metro areas: the others stay modelled."""
    found = places(("In", (), "PPLA", 9e6), ("Out", (), "PPLA", 9e6), ("Abroad", (), "PPLA", 9e6, "XB"))
    found.lat[:], found.lon[:] = [0.5, 5, 0.5], [0.5, 5, 0.5]
    drawn, _ = official.draw(listing(metro("a", ["u1"])), lambda name: Units())
    areas = [fua.Area(i, c, "", 1, [], city=i) for i, c in enumerate(["XA", "XA", "XB"])]
    assert [a.number for a in official.replaced(areas, drawn, found)] == [1, 2]
    assert official.replaced([], drawn, found) == []
