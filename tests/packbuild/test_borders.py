"""packbuild.borders: which strips along a land border change country, and which keep today's answer.

Two square countries, AT west of the line at 10 E and DE east of it, 47-48 N. Natural Earth draws the
line at 10 E; the official one is given per test."""

import json
from pathlib import Path

import numpy as np
import pytest

shapely = pytest.importorskip("shapely")  # the `borders` dependency group

from packbuild import quality_points  # noqa: E402
from packbuild.admin2 import candidates  # noqa: E402
from packbuild.borders import correct, lines, review, rules  # noqa: E402
from packbuild.borders.lines import Official  # noqa: E402
from packbuild.borders.shapes import from_features  # noqa: E402
from placewise.constants.countries.countries import BY_ALPHA2  # noqa: E402
from placewise.model import Feature, Outline  # noqa: E402
from placewise.packs.writer import LayerData  # noqa: E402

NE_LINE = 10.0
KM = 1 / 76.0  # a kilometre in degrees of longitude at 47 N


def box(south, west, north, east):
    ring = ((south, west), (south, east), (north, east), (north, west), (south, west))
    return Outline((ring,))


def layer(name, ids, outlines, **columns):
    features = [Feature((o,), {}, i) for i, o in zip(ids, outlines, strict=True)]
    return LayerData(name, "polygon", {"id": ids, **columns}, ("naturalearth",), features=features)


def world(codes=("AT", "DE"), areas=(), cities=()):
    """countries, admin1 (each country in a south and a north half), worldviews and cities."""
    west, east = codes
    countries = layer(
        "countries", [f"iso:{west}", f"iso:{east}"], [box(47, 9, 48, NE_LINE), box(47, NE_LINE, 48, 11)],
        iso2=[west, east], adm0_a3=["W", "E"],
    )  # fmt: skip
    admin1 = layer(
        "admin1", ["w-s", "w-n", "e-s", "e-n"],
        [box(47, 9, 47.5, NE_LINE), box(47.5, 9, 48, NE_LINE),
         box(47, NE_LINE, 47.5, 11), box(47.5, NE_LINE, 48, 11)],
        adm0_a3=["W", "W", "E", "E"],
    )  # fmt: skip
    worldviews = layer("worldviews", [f"a{i}" for i in range(len(areas))], list(areas))
    lat, lon, country = zip(*cities, strict=True) if cities else ((), (), ())
    columns = {"id": list(country), "country": list(country), "name": list(country)}
    return (
        countries,
        admin1,
        worldviews,
        LayerData("cities", "point", columns, ("geonames",), lat=lat, lon=lon),
    )


def official(west=None, east=None, codes=("AT", "DE")):
    out = Official()
    for code, line, (a, b) in ((codes[0], west, (9, None)), (codes[1], east, (None, 11))):
        if line is not None:
            box_ = shapely.box(a if a is not None else line, 47, b if b is not None else line, 48)
            out.add(code, [box_], f"source-{code}")
    return out


def country_at(countries, lat, lon):
    hits = [f.id for f in countries.features if f.contains(lat, lon)]
    assert len(hits) <= 1, "two countries hold the point"
    return hits[0] if hits else None


def unit_at(admin1, lat, lon):
    return [f.id for f in admin1.features if f.contains(lat, lon)]


def test_the_ground_between_the_two_lines_changes_country_and_unit():
    line = NE_LINE - 2 * KM
    countries, admin1, report = correct(*world(), official(west=line, east=line))
    inside = NE_LINE - 1 * KM
    assert country_at(countries, 47.25, inside) == "iso:DE"
    assert unit_at(admin1, 47.25, inside) == ["e-s"] and unit_at(admin1, 47.75, inside) == ["e-n"]
    assert country_at(countries, 47.25, line - KM) == "iso:AT"
    assert not report.held and list(report.moves) == [(0, 1)]
    assert "source-AT" in countries.sources or "source-DE" in countries.sources
    assert countries.sources == admin1.sources and countries.sources[0] == "naturalearth"


def test_countries_still_tile_the_ground_and_agree_with_their_units():
    line = NE_LINE + 3 * KM
    countries, admin1, _ = correct(*world(), official(west=line, east=line))
    west, east = from_features(countries.features)
    assert shapely.intersection(west, east).area == pytest.approx(0, abs=1e-9)
    assert shapely.union(west, east).area == pytest.approx(2.0, abs=1e-9)
    units = from_features(admin1.features)
    for country, own in ((west, units[:2]), (east, units[2:])):
        assert shapely.symmetric_difference(shapely.union_all(own), country).area < 1e-9


def test_two_official_lines_apart_move_nothing_between_them():
    countries, _, report = correct(*world(), official(west=NE_LINE - 3 * KM, east=NE_LINE - 1 * KM))
    assert country_at(countries, 47.25, NE_LINE - 2 * KM) == "iso:AT"  # neither's: today's answer
    assert list(report.strips.undecided) == [(0, 1)]


def test_a_river_both_outlines_stop_at_stays_where_it_is():
    # both extents end at their own bank, 300 m apart; Natural Earth has the river in the west
    west, east = NE_LINE - 2.3 * KM, NE_LINE - 2 * KM
    countries, _, _ = correct(*world(), official(west=west, east=east))
    assert country_at(countries, 47.25, (west + east) / 2) == "iso:AT"
    assert country_at(countries, 47.25, NE_LINE - KM) == "iso:DE"


def _tidied(left, closed=()):
    """What moves from a square to the one east of it when `left` is a pocket the strip left out."""
    west, east = shapely.box(9, 47, 10, 48), shapely.box(10, 47, 11, 48)
    strip = shapely.difference(shapely.box(9.98, 47.2, 10, 47.8), left)
    return review.tidy(np.array([west, east]), {(0, 1): strip}, list(closed)).get((0, 1))


def test_a_pocket_left_in_a_strip_goes_with_it_unless_the_ground_is_contested():
    pocket, large = shapely.box(9.99, 47.5, 9.991, 47.501), shapely.box(9.985, 47.5, 9.995, 47.51)
    assert _tidied(pocket).contains(pocket.centroid)
    assert not _tidied(large).contains(large.centroid)
    assert not _tidied(pocket, closed=[pocket.buffer(0.001)]).contains(pocket.centroid)


def test_a_crumb_cut_off_from_its_new_country_stays():
    west, east = shapely.box(9, 47, 10, 48), shapely.box(10, 47, 11, 48)
    crumb = shapely.box(9.97, 47.5, 9.971, 47.501)
    assert review.tidy(np.array([west, east]), {(0, 1): shapely.MultiPolygon([crumb])}, []) == {}


def test_contested_ground_moves_to_no_third_country():
    strip, held = shapely.box(9.9, 47, 10, 48), shapely.box(9.9, 47.4, 10, 47.5)
    moved = review.apart({(0, 1): strip, (2, 1): held}, [held])
    assert list(moved) == [(0, 1)]
    assert not moved[0, 1].contains(held.centroid) and moved[0, 1].area == pytest.approx(0.09)


def test_no_line_comes_from_a_file_the_project_refuses_or_holds():
    """The countries packbuild.admin2.candidates refuses or holds for their origin, and every country
    whose record is refused or undecided for it: GADM, OpenStreetMap, EuroGeographics, old GAUL ..."""
    held = {*candidates.COD_REFUSED, *candidates.COD_HELD}
    assert {"BGR", "CHE", "CZE", "HUN", "MDA", "MOZ", "POL", "ROU", "SVK", "TUR"} <= held
    assert not held & set(rules.ORIGIN_LINES) and all(map(rules.refused, held))
    assert not {BY_ALPHA2[c].alpha3 for c in rules.NO_LINE} & set(rules.ORIGIN_LINES)
    # records refused because their units are no towns, or for a file that isn't COD-AB's
    unfit = {"AUS", "GBR", "GRC", "IRL", "JAM", "KHM", "LAO", "NZL", "URY", "UZB", "ZAF"}
    for folder in ("municipal_records", "state_records"):
        for path in sorted((Path(rules.__file__).parent.parent / folder).glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            # held for which copy of a file to take, not for its origin: ORIGIN_LINES are read only with
            # --border-cod-ab, which waits for the same decision as OCHA's files
            if record["reasons"][0].startswith(("Held: OCHA's file on HDX", "Held: geoBoundaries' copy")):
                continue
            if record["status"] in ("refused", "needs-decision") and path.stem not in unfit:
                assert rules.refused(path.stem), f"{path.stem}: a record holds it, and its line is used"


def test_only_a_countrys_own_units_in_a_pack_are_its_line(monkeypatch):
    """COD-AB's units have FAO GAUL's outer edge; of the others the states come first."""

    class Pack(list):
        name = "x"

    def units(name, sources, codes, west):
        rows = [box(47, west, 48, 10)] * len(codes)
        columns = {"id": list(codes), "country": list(codes), "source": list(sources)}
        return _Layer(name, columns, rows)

    pack = Pack([units("admin2", ["ocha-cod-ab", "bkg-vg250", "x"], ["AT", "DE", "HK"], 9),
                 units("states", ["bkg-vg250"], ["DE"], 9.5),
                 units("lakes", ["hydrolakes"], ["-"], 9)])  # fmt: skip
    monkeypatch.setattr("placewise.packs.open_pack", lambda path: pack)
    monkeypatch.setattr(lines, "from_layer", lambda layer: layer.outlines)
    found = lines.read(packs=["x.pw"])
    assert found.sources == {"DE": "bkg-vg250"} and found.extents["DE"][0].bounds[0] == 9.5
    assert len(found.lakes) == 1
    pack[:] = [units("provinces", ["statcan"], ["ON"], 9)]
    pack.name = "can"
    with pytest.raises(ValueError, match="lakes"):
        lines.read(packs=["x.pw"])
    pack.append(units("lakes", ["hydrolakes"], ["-"], 9))
    assert lines.read(packs=["x.pw"]).sources == {"CA": "statcan"}


class _Layer:
    def __init__(self, name, columns, outlines):
        self.name, self.columns, self.fields, self.sources = name, columns, columns, ("s",)
        self.outlines = [shapely.Polygon([(x, y) for y, x in o.rings[0]]) for o in outlines]

    def column(self, name):
        return self.columns[name]


def test_ground_two_countries_would_gain_stays():
    moved = review.apart({(0, 1): shapely.box(0, 0, 2, 1), (0, 2): shapely.box(1, 0, 3, 1)}, [])
    assert moved[0, 1].equals(shapely.box(0, 0, 1, 1)) and moved[0, 2].equals(shapely.box(2, 0, 3, 1))


def test_ground_a_line_leaves_goes_to_the_neighbour_whose_own_line_has_it():
    """Gabon's line leaves Ebebiyin out: to Equatorial Guinea, whose has it, and to Cameroon, which has
    no line here."""
    ground = {(0, 1): shapely.box(0, 0, 2, 1), (0, 2): shapely.box(1, 0, 3, 1)}
    moved = review.apart(ground, [], own={1})
    assert moved[0, 1].equals(shapely.box(0, 0, 2, 1)) and moved[0, 2].equals(shapely.box(2, 0, 3, 1))


def test_a_strip_a_little_too_wide_is_cut_there_alone():
    """Vietnam's line reaches 9.9 km at the coast beside Móng Cái: the town itself, 1 km in, moves."""
    near, wide = NE_LINE - KM, NE_LINE - 6 * KM
    line = shapely.Polygon([(near, 47), (11, 47), (11, 48), (near, 48),
                            (near, 47.55), (wide, 47.5), (near, 47.45)])  # fmt: skip
    evidence = Official()
    evidence.add("DE", [line], "s")
    countries, _, report = correct(*world(), evidence)
    assert country_at(countries, 47.44, NE_LINE - KM / 2) == "iso:DE"
    assert country_at(countries, 47.5, NE_LINE - 5.5 * KM) == "iso:AT" and report.held


def test_one_country_alone_reaches_a_few_kilometres():
    near = correct(*world(), official(east=NE_LINE - 2 * KM))[0]
    assert country_at(near, 47.25, NE_LINE - KM) == "iso:DE"
    far, _, report = correct(*world(), official(east=NE_LINE - 12 * KM))
    assert country_at(far, 47.25, NE_LINE - KM) == "iso:AT"
    assert "km from Natural Earth's" in report.held[0].reason


def test_disputed_ground_and_held_borders_keep_their_answer():
    line, point = NE_LINE - 2 * KM, (47.25, NE_LINE - KM)
    area = box(47.2, 9.95, 47.3, 10.05)
    countries, _, _ = correct(*world(areas=[area]), official(west=line, east=line))
    assert country_at(countries, *point) == "iso:AT"
    assert country_at(countries, 47.75, point[1]) == "iso:DE"  # away from it the line moves
    pair = ("RU", "UA")
    countries, _, report = correct(*world(pair), official(west=line, east=line, codes=pair))
    assert country_at(countries, *point) == "iso:RU"
    assert [h.reason for h in report.held] == [rules.WAR] and not report.moves


def test_a_town_that_says_otherwise_stops_the_move_around_it():
    line, lon = NE_LINE - 2 * KM, NE_LINE - KM
    cities = [(47.25, lon, "AT"), (47.75, lon, "DE")]
    countries, _, report = correct(*world(cities=cities), official(west=line, east=line))
    assert country_at(countries, 47.25, lon) == "iso:AT"
    assert country_at(countries, 47.75, lon) == "iso:DE"
    assert "GeoNames has AT in AT" in report.held[0].reason


def test_a_gap_between_a_countrys_units_is_not_the_neighbours():
    out = Official()
    units = [shapely.box(9, 47, 10, 47.4999), shapely.box(9, 47.5001, 10, 48)]
    out.add("AT", units, "s")
    assert correct(*world(), out)[2].moves == {}


def test_a_line_that_leaves_ground_to_the_neighbour_reaches_further():
    """Uzbekistan's leaves Zhetisay to Kazakhstan; Natural Earth has it Uzbek."""
    line, point = NE_LINE - 7 * KM, (47.25, NE_LINE - KM)
    assert country_at(correct(*world(), official(west=line))[0], *point) == "iso:DE"
    assert country_at(correct(*world(), official(east=line))[0], *point) == "iso:AT"


def test_a_line_that_stops_at_a_shore_gives_no_lake_away():
    """The US states end at the shore of Lake Ontario, Malawi's districts at Lake Malawi's: a trial pack
    had half of either lake in the country across it."""
    shore = NE_LINE - 7 * KM
    evidence = Official(lakes=[shapely.box(shore, 47.2, 10.1, 47.3)])
    evidence.add("AT", [shapely.box(9, 47, NE_LINE, 48).difference(evidence.lakes[0])], "s")
    countries, _, _ = correct(*world(), evidence)
    for lon in (NE_LINE - KM, shore + KM / 4, shore - KM / 4):
        assert country_at(countries, 47.25, lon) == "iso:AT"
    evidence = Official()  # what it does without
    evidence.add(
        "AT", [shapely.box(9, 47, NE_LINE, 48).difference(shapely.box(shore, 47.2, 10.1, 47.3))], "s"
    )
    assert country_at(correct(*world(), evidence)[0], 47.25, NE_LINE - KM) == "iso:DE"


def test_india_brings_no_line_and_held_pairs_are_sorted():
    out = Official()
    out.add("IN", [shapely.box(0, 0, 1, 1)], "indiapost")
    assert out.extents == {}
    assert all(pair == tuple(sorted(pair)) for pair in rules.HELD_PAIRS)
    assert rules.held_pair("UA", "RU") and rules.held_pair("ne:KAB", "KZ") and rules.held_pair("LB", "IL")
    assert rules.held_pair("DE", "CH") == ""


def test_no_place_the_quality_check_asks_lies_on_held_ground():
    """Everest Base Camp and Kodari may follow Nepal's line; Humla and pillar 57 in Dolakha may not."""
    for code, name, lat, lon in quality_points.POINTS:
        for place, (south, west, north, east) in rules.HELD_PLACES.items():
            assert not (south <= lat <= north and west <= lon <= east), (code, name, place)
