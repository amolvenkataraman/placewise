"""The OpenStreetMap study (packbuild.osm, placewise-data#10): level mapping, polygons, the source
classes kept apart in packbuild coverage's keys, boundary agreement and the threshold rules. Needs
neither pyosmium nor GDAL: those only read the archived files."""

import numpy as np
import pytest
from test_coverage import POLICY, box, tif_bytes, write_packs

from packbuild.coverage import grid, layers
from packbuild.coverage.compute import Coverage
from packbuild.osm import extract, levels, measure, report, study
from packbuild.polygons import _inside
from packbuild.sources import SOURCES
from packbuild.sources.ghsl.geotiff import GeoTiff
from placewise.packs import LayerData, open_pack, write_pack


def test_levels_map_openstreetmap_admin_levels_per_country():
    assert levels.placewise_level("CN", 5) == 2  # prefectures
    assert levels.placewise_level("CN", 6) == 3  # counties
    assert levels.placewise_level("CN", 8) is None
    assert levels.placewise_level("JP", 7) == 2
    assert levels.placewise_level("ZZ", 6) is None
    # every study country has a mapping, and every OSM level is a kept one
    for c in study.COUNTRIES:
        assert c.code in levels.LEVELS
        assert set(levels.LEVELS[c.code].values()) <= set(extract.LEVELS)


def test_the_representative_point_lies_inside_a_c_shape():
    # a C open to the east: its bounding box's centre is outside, in the gap
    c = np.array([(0, 0), (3, 0), (3, 1), (1, 1), (1, 2), (3, 2), (3, 3), (0, 3), (0, 0)], dtype=float)
    lon, lat = extract.representative_point([[c]])
    assert _inside(c, (lon, lat))
    assert not _inside(c, (1.5, 1.5))  # the box centre


def test_features_keep_holes_whatever_the_winding(tmp_path):
    # WKB's convention (shell counter-clockwise, hole clockwise), as libosmium writes it
    shell = np.array([(0, 0), (0.1, 0), (0.1, 0.1), (0, 0.1), (0, 0)], dtype=float)
    hole = np.array([(0.04, 0.04), (0.04, 0.06), (0.06, 0.06), (0.06, 0.04), (0.04, 0.04)], dtype=float)
    (feature,) = study.features([([[shell, hole]], "r1")], tolerance_m=1.0)
    assert len(feature.outlines) == 1 and len(feature.outlines[0].rings) == 2
    layer = LayerData("level6", "polygon", {"id": ["r1"], "name": ["A"]}, ("synthetic",), features=[feature])
    path = write_pack(tmp_path, "x-sa", "2026.12", [layer], created="2026-12-15T00:00:00Z")
    layer = open_pack(path)["level6"]
    assert layer.query(0.02, 0.02) == 0 and layer.query(0.05, 0.05) == -1


def test_keys_of_keeps_each_class_apart_and_feeds_its_unions():
    attr = layers.Spec("attr:admin", 2)
    assert measure.keys_of("usa/counties", attr, "*") == [
        ("attr:admin", 2, "*"), ("attr+osm:admin", 2, "*"),
        ("attr+blocked:admin", 2, "*"), ("all:admin", 2, "*"),
    ]  # fmt: skip
    osm = layers.Spec("osm:admin", 2)
    assert measure.keys_of("chn-sa/level5", osm, "local") == [
        ("osm:admin", 2, "local"), ("attr+osm:admin", 2, "local"), ("all:admin", 2, "local"),
        (study.OSM_LEVEL, 5, "local"), (study.OSM_SUB, None, "local"),
    ]  # fmt: skip
    assert measure.keys_of("world/admin1", layers.Spec("admin", 1), "*") == [("admin", 1, "*")]
    # China's county level stands in for admin 2 where the prefecture level has no unit
    county = layers.Spec("osm:admin", 3)
    assert measure.keys_of("chn-sa/level6", county, "*") == [
        ("osm:admin", 3, "*"), ("attr+osm:admin", 3, "*"), ("all:admin", 3, "*"),
        ("osm:admin", 2, "*"), ("attr+osm:admin", 2, "*"), ("all:admin", 2, "*"),
        (measure.OSM_LEVEL, 6, "*"), (measure.OSM_SUB, None, "*"),
    ]  # fmt: skip
    assert (measure.OSM_LEVEL, 6, "*") in measure.keys_of("jpn-sa/level6", county, "*")
    assert ("osm:admin", 2, "*") not in measure.keys_of("jpn-sa/level6", county, "*")


def test_coverage_measures_each_class_and_their_union(tmp_path):
    """The US of test_coverage's synthetic world: counties (attribution-only) over its left two
    columns (40 of 60 people); an OpenStreetMap level over its right half (20 people, named
    locally); together they answer all 60."""
    world, usa = write_packs(tmp_path / "packs")
    lon = usa["counties"].bboxes()[:, 3].max()
    osm = LayerData("level6", "polygon", {"id": ["r1"], "name": ["Ost"], "name_en": [""]}, (study.OSM,),
                    features=[box(-0.1, lon, 0.0, 0.1)])  # fmt: skip
    sa = open_pack(write_pack(tmp_path / "packs", "usa-sa", "2026.12", [osm], created="2026-12-15T00:00:00Z"))
    specs = {
        "usa/counties": layers.Spec("attr:admin", 2),
        "usa-sa/level6": layers.Spec("osm:admin", 2, {"name": layers.LOCAL, "name_en": layers.EN}),
    }
    cells = list(grid.blocks(GeoTiff(tif_bytes()), 1))
    doc, _ = measure.measure([world, usa, sa], specs, cells, ["US"], policy=POLICY)
    s = doc["US"]["shares"]
    assert s["attr:admin2:*"][0] == pytest.approx(40 / 60, abs=1e-6)
    assert s["osm:admin2:*"][0] == pytest.approx(20 / 60, abs=1e-6)
    assert s["osm:admin2:local"][0] == pytest.approx(20 / 60, abs=1e-6)
    assert s["attr+osm:admin2:*"][0] == pytest.approx(1.0)
    assert s["blocked:admin2:*"][0] == 0
    assert doc["US"]["osm_levels"]["6:*"][0] == pytest.approx(20 / 60, abs=1e-6)
    assert report.gain(doc["US"], 2) == pytest.approx((20 / 60, 20), rel=1e-5)


def test_a_plain_coverage_run_is_unchanged_by_the_hooks(tmp_path):
    world, usa = write_packs(tmp_path / "packs")
    cov = Coverage([world, usa], views=[], policy=POLICY).run(grid.blocks(GeoTiff(tif_bytes()), 1))
    assert ("admin", 2, "*") in cov.keys and not any(":" in k[0] for k in cov.keys)


class _Layer:
    def __init__(self, names, field="name"):
        self.count, self.fields, self._names = len(names), {field: "str"}, names

    def column(self, field):
        return self._names


def test_agreement_pairs_units_by_mutual_best_match():
    ref, osm = _Layer(["Alpha", "Beta", "Gamma"], "name_de"), _Layer(["alpha", "Bet", "Other"])
    n = osm.count + 1

    def pair(r, o):
        return r * n + o + 1

    pairs = {  # (reference unit, OSM unit) -> people, land, cells
        pair(0, 0): np.array([90.0, 9, 9]),
        pair(0, 1): np.array([10.0, 1, 1]),
        pair(1, 1): np.array([50.0, 5, 5]),
        pair(2, 1): np.array([60.0, 6, 6]),
        pair(2, -1): np.array([40.0, 4, 4]),  # no OSM unit there
    }
    e = {"code": "DE", "level": 2, "ref": "deu-attr/admin2", "layer": ref, "osm": osm, "pairs": pairs}
    doc = measure._agreement_doc(e)
    # Alpha and OSM 0 choose each other; OSM 1 holds more of Gamma (60) than of Beta (50), so Beta's
    # best (OSM 1) prefers Gamma and Beta stays unmatched
    assert doc["matched_units"] == 2
    assert doc["population"] == pytest.approx((90 + 60) / 250)
    assert doc["matched_names_equal"] == pytest.approx(0.5)  # "Alpha" == "alpha"; "Gamma" != "Bet"
    assert doc["osm"] == "deu-sa/level6"


def _doc(attr, osm, union, agreement=None, people=10_000_000):
    shares = {}
    for level in (2, 3):
        for cls, v in (
            ("attr", attr),
            ("osm", osm),
            ("attr+osm", union),
            ("attr+blocked", attr),
            ("all", union),
        ):
            for lang in ("*", "local"):
                shares[f"{cls}:admin{level}:{lang}"] = [v, v]
            shares[f"{cls}:locality:local"] = [v, v]
    return {
        "countries": {"RU": {"population": people, "shares": shares}},
        "agreement": agreement or [],
        "sa_packs": {"rus": {"layers": {
            "level6": {"bytes": 100, "deflate": 50}, "level8": {"bytes": 10, "deflate": 5},
        }}},
    }  # fmt: skip


def test_rules_ship_a_level_only_with_enough_gain_and_quality():
    doc = _doc(attr=0.0, osm=0.95, union=0.95)
    strict = report.apply(doc, report.RULES["strict"])
    assert [(p["pack"], p["levels"], p["verified"], p["deflate"]) for p in strict] == [
        ("rus-sa", [2, 3], False, 55)
    ]
    # OSM that covers too little of the country fails the completeness check
    assert report.apply(_doc(0.0, 0.4, 0.4), report.RULES["permissive"]) == []
    # a level the baseline already answers gains nothing
    assert report.apply(_doc(0.97, 0.95, 0.99), report.RULES["permissive"]) == []
    # where a reference exists, its agreement decides, and the pack is verified
    bad = [
        {"country": "RU", "level": 2, "population": 0.5},
        {"country": "RU", "level": 3, "population": 0.99},
    ]
    (only,) = report.apply(_doc(0.0, 0.95, 0.95, bad), report.RULES["strict"])
    assert only["levels"] == [3] and only["verified"]
    # a small country is below the strict floor of people
    assert report.apply(_doc(0.0, 0.95, 0.95, people=500_000), report.RULES["strict"]) == []
    # sizes become release assets as the planner pools them: under 2 MiB, Russia joins a pool
    (pooled,) = report.assets(strict)
    assert pooled["countries"] == ["RU"] and pooled["deflate"] == 55
    # the summary renders from the doc alone
    doc["proposals"] = report.proposals(doc)
    doc.update(generator="test", grid={"cells": 1, "block": 2},
               inputs={"population": {"credit": "GHS-POP", "changes": "blocks"}})  # fmt: skip
    doc["countries"]["RU"]["osm_levels"] = {"6:*": [0.95, 0.9], "6:local": [0.95, 0.9]}
    assert "| RU |" in report.markdown(doc)


def test_openstreetmap_is_registered_share_alike_and_only_in_sa_packs():
    osm = SOURCES[study.OSM]
    assert osm.share_alike and osm.licence == "ODbL-1.0"
    # data#10 decided (2026-12-16): only the -sa packs use it
    assert osm.used_in and all(u.split("/")[0].endswith("-sa") for u in osm.used_in)
    assert osm.derived_database
    for c in study.COUNTRIES:
        assert set(c.downloads) <= set(osm.downloads)
