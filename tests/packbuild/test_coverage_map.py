"""placewise-data's README map: the grade (packbuild.coverage.grade), the map
(packbuild.coverage.worldmap) and the banner, README blocks, coverage/map.md and --check
(packbuild.coverage.readme)."""

import json
import math

import pytest

from packbuild.coverage import __main__ as cli
from packbuild.coverage import readme, worldmap
from packbuild.coverage.grade import EXTRAS, THRESHOLD, Grade, grade, grades

ALL_LAYERS = {
    "usa/states": "admin",
    "usa/places": "locality",
    "usa-parks/parks_state": "park",
    "usa-parks-local/parks_local": "park",
    "world-water/lakes": "water",
    "world-notable/notable": "poi",
    "world/airports": "poi",
}


def shares(a1=1.0, a2=0.0, city=0.0, postal=0.0, metro=0.0, region=0.0, a0=1.0, local=None):
    out = {"admin0:*": a0, "admin1:*": a1, "admin2:*": a2, "admin3:*": 0.0, "locality:*": city}
    out.update({"postal:*": postal, "metro:*": metro, "region:*": region})
    for key, value in (local or {}).items():
        out[f"{key}:local"] = value
    return out


def features(per_country):
    """The report's `features`: {layer: {"attributes": {"name:en": {country: [n, n, 1.0]}}}}."""
    out = {}
    for code, layers in per_country.items():
        for layer in layers:
            entry = out.setdefault(
                layer, {"layer": ALL_LAYERS.get(layer, "x"), "attributes": {"name:en": {}}}
            )
            entry["attributes"]["name:en"][code] = [3, 3, 1.0]
    return out


def report_doc(countries, feats=None, version="2026.12", computed="2026-12-15", population=None):
    doc = {
        "data_version": version,
        "computed": computed,
        "grid": {"block": 5},
        "features": features(feats or {}),
        "worldviews": {
            "de_facto": {
                "countries": {
                    c: (
                        None
                        if s is None
                        else {"population": (population or {}).get(c, 100), "population_share": s}
                    )
                    for c, s in countries.items()
                }
            }
        },
    }
    if population:
        doc["grid"]["population"] = sum(population.values())
    return doc


FULL = shares(a2=1.0, city=1.0, postal=0.95, metro=0.9, region=0.3)


OFFICIAL = ["usa/states", "usa/places"]


@pytest.mark.parametrize(
    ("share", "layers", "level"),
    [
        (None, [], 0),  # not measured
        (shares(a0=None), [], 0),
        (shares(a1=0.5, city=1.0), OFFICIAL, 0),  # nothing below the country for most people
        (shares(city=0.5), OFFICIAL, 1),  # region only: too few people get a city
        (shares(city=THRESHOLD), [], 2),  # the threshold itself counts
        (shares(a2=1.0, city=0.99, postal=1.0), ["world/airports", "world-water/lakes"], 2),  # points only
        (shares(city=1.0), ["usa/places"], 2),  # city boundaries on Natural Earth state lines
        (shares(city=1.0), ["usa/states"], 2),  # official states, city points
        (shares(city=1.0), ["ind/cities"], 2),  # India: cities on PIN-built states
        (shares(city=1.0), OFFICIAL, 3),  # accurate, no extras
        (shares(a2=1.0, city=1.0), [*OFFICIAL, "world/airports"], 3),  # accurate, 2 extras
        (shares(a2=1.0, city=1.0), [*OFFICIAL, "world/airports", "world-water/lakes"], 4),  # 3: some
        (
            shares(a2=1.0, city=1.0, postal=1.0),
            [*OFFICIAL, "world/airports", "world-water/lakes", "world-notable/notable"],
            4,  # 5 extras: still some
        ),
        (
            shares(a2=1.0, city=1.0, postal=1.0),
            [
                *OFFICIAL,
                "world/airports",
                "world-water/lakes",
                "world-notable/notable",
                "usa-parks/parks_state",
            ],
            5,  # 6 extras: most
        ),
        (FULL, list(ALL_LAYERS), 5),
    ],
)
def test_grade_levels(share, layers, level):
    doc = report_doc({"XX": share}, {"XX": layers})
    assert grade(doc, "XX").level == level


def test_grade_lists_extras_and_why():
    doc = report_doc(
        {"US": FULL, "FR": shares(a2=1.0, city=1.0)}, {"US": list(ALL_LAYERS), "FR": ["world/airports"]}
    )
    us, fr = grade(doc, "US"), grade(doc, "FR")
    assert us.extras == EXTRAS and us.missing == () and us.label == "Most extras"
    assert "official state and city boundaries" in us.why
    assert fr.extras == ("counties and districts", "airports")
    assert "postcodes" in fr.missing and "Approximate" == fr.label
    assert "nearest GeoNames point" in fr.why
    assert grade(doc, "VA") == Grade(0, why="not measured: no population cell falls in it")


def test_other_countries_layers_do_not_count():
    doc = report_doc({"US": shares(city=1.0), "MX": shares(city=1.0)}, {"US": OFFICIAL})
    assert grade(doc, "US").level == 3 and grade(doc, "MX").level == 2


def test_grades_reads_de_facto_and_skips_unclaimed():
    doc = report_doc({"FR": shares(city=1.0), "-": shares(), "VA": None})
    assert {c: g.level for c, g in grades(doc).items()} == {"FR": 2, "VA": 0}


def test_equal_earth():
    assert worldmap.equal_earth(0, 0) == (0.0, 0.0)
    x, y = worldmap.equal_earth(0, 180)
    assert x == pytest.approx(math.pi / (math.sqrt(3) / 2 * 1.340264)) and y == 0
    assert worldmap.equal_earth(90, 0)[1] == pytest.approx(1.317362, abs=1e-6)  # the paper's pole
    assert worldmap.equal_earth(-45, -90) == pytest.approx(tuple(-v for v in worldmap.equal_earth(45, 90)))
    assert worldmap.to_map(0, 180) == (worldmap.WIDTH // 2, 0)


def test_simplify_ring():
    square = [(0, 0), (50, 0), (100, 0), (100, 50), (100, 100), (0, 100), (0, 0)]
    assert sorted(worldmap.simplify_ring(square)) == [(0, 0), (0, 100), (100, 0), (100, 100)]
    assert worldmap.simplify_ring([(0, 0), (1, 0), (0, 0)]) == []


def test_country_path_dot_for_tiny_country():
    tiny = [[(43.73, 7.41), (43.75, 7.41), (43.75, 7.44), (43.73, 7.41)]]  # Monaco-sized
    d = worldmap.country_path(tiny)
    assert "a" in d and "l" not in d
    big = [[(0, 0), (0, 20), (20, 20), (20, 0), (0, 0)]]
    assert worldmap.country_path(big).count("M") == 1


RELEASE = {"data_version": "2026.12", "placewise_version": "0.3.0", "status": "in progress"}
COUNTRIES = [
    worldmap.Country("FR", "France", worldmap.country_path([[(42, -4), (51, -4), (51, 8), (42, 8)]])),
    worldmap.Country(
        "US",
        "United States <of America>",
        worldmap.country_path([[(25, -125), (49, -125), (49, -67), (25, -67)]]),
    ),
    worldmap.Country(
        "VA", "Vatican", worldmap.country_path([[(41.90, 12.45), (41.91, 12.45), (41.91, 12.46)]])
    ),
]

DOC = report_doc(
    {"FR": shares(a2=1.0, city=1.0, local={"admin2": 0.97}), "US": FULL, "VA": None},
    {"US": list(ALL_LAYERS), "FR": ["world/airports"]},
    population={"FR": 68, "US": 332, "VA": 0},
)


def test_render_is_deterministic_and_reads_back():
    svg = worldmap.render(COUNTRIES, DOC, RELEASE)
    assert svg == worldmap.render(list(COUNTRIES), json.loads(json.dumps(DOC)), dict(RELEASE))
    assert worldmap.parse_outline(svg) == COUNTRIES
    assert worldmap.render(worldmap.parse_outline(svg), DOC, RELEASE) == svg
    assert 'id="c-US" data-name="United States &lt;of America&gt;" class="v5"' in svg
    assert 'id="c-FR" data-name="France" class="v2"' in svg
    assert 'id="c-VA" data-name="Vatican" class="v0"' in svg
    assert "<title>France (FR): Approximate. The city is the nearest GeoNames point" in svg
    assert "Missing: postcodes" in svg
    assert "data 2026.12, computed 2026-12-15" in svg
    assert "Targeted release: data 2026.12 for placewise 0.3.0 (in progress)" in svg
    for label in ("No data", "Region only", "Approximate", "Accurate", "Some extras", "Most extras"):
        assert f">{label}</text>" in svg
    assert "1 country · 83.0% of people" in svg and "none yet" in svg


def test_render_fixes_natural_earth_names():
    pga = worldmap.Country("PGA", "Wake Island", COUNTRIES[2].d)
    svg = worldmap.render([*COUNTRIES, pga], DOC, RELEASE)
    assert 'id="c-PGA" data-name="Spratly Islands"' in svg


def test_counts():
    assert worldmap.counts(COUNTRIES, grades(DOC)) == {0: 1, 1: 0, 2: 1, 3: 0, 4: 0, 5: 1}


README = """<!-- release:begin -->
<!-- release:end -->

# placewise-data

<!-- map:begin -->
old
<!-- map:end -->

Rest.
"""


@pytest.fixture
def data(tmp_path):
    (tmp_path / "release.json").write_text(json.dumps(RELEASE))
    computed = tmp_path / "coverage" / "computed"
    computed.mkdir(parents=True)
    (computed / "2026.11.1.json").write_text(json.dumps(report_doc({"FR": None}, version="2026.11.1")))
    (computed / "2026.12.json").write_text(json.dumps(DOC))
    (computed / "admin2-sources.json").write_text("{}")
    (tmp_path / "README.md").write_text(README)
    (tmp_path / "coverage" / "map.svg").write_text(
        worldmap.render(COUNTRIES, DOC, {**RELEASE, "status": "frozen"})
    )
    return tmp_path


def test_map_command_writes_then_checks(data, capsys):
    assert cli.main(["map", "--data", str(data), "--check"]) == 1  # README blocks, map status, no map.md
    assert "stale: coverage/map.svg, README.md, coverage/map.md" in capsys.readouterr().err
    assert cli.main(["map", "--data", str(data)]) == 0
    assert cli.main(["map", "--data", str(data), "--check"]) == 0
    text = (data / "README.md").read_text()
    assert text.startswith("<!-- release:begin (generated by `python -m packbuild.coverage map`")
    assert "**Targeted release: data 2026.12 for placewise 0.3.0** (in progress: not released yet)" in text
    assert "](coverage/map.svg)" in text and "coverage/computed/2026.12.json" in text
    assert "| Most extras | accurate, with 6 or more of the 9 extras | 1 | 83.0% |" in text
    assert "[`coverage/map.md`](coverage/map.md)" in text
    assert text.rstrip().endswith("Rest.") and "\nold\n" not in text
    svg = (data / "coverage" / "map.svg").read_text()
    assert worldmap.parse_outline(svg) == COUNTRIES

    (data / "release.json").write_text(json.dumps({**RELEASE, "status": "published"}))
    assert cli.main(["map", "--data", str(data), "--check"]) == 1
    (data / "release.json").write_text(json.dumps(RELEASE))
    (data / "coverage" / "computed" / "2026.12.1.json").write_text(
        json.dumps({**DOC, "data_version": "2026.12.1"})
    )
    assert cli.main(["map", "--data", str(data), "--check"]) == 1  # a newer report


def test_details_markdown(data):
    assert cli.main(["map", "--data", str(data)]) == 0
    md = (data / "coverage" / "map.md").read_text()
    assert md.startswith("# Coverage by country: details behind the map")
    assert "(data 2026.12, computed 2026-12-15, from [`computed/2026.12.json`](computed/2026.12.json))" in md
    assert "| admin 2 | 2 |" in md  # admin depth: France and the US
    assert "| admin 2 | 1 | 17.0% |" in md  # France's admin 2 named in a local language
    assert "| United States &lt;of America&gt; | US | Most extras | admin 2 | 100% | – / – / – |" in md
    assert (
        "| France | FR | Approximate | admin 2 | 100% | – / 97% / – | counties and districts, airports |"
        in md
    )
    assert "| Vatican | VA | No data | – | – | – | – |" in md
    assert md.index("| United States") < md.index("| France") < md.index("| Vatican")  # best first


def test_latest_report_is_calver_order(data):
    computed = data / "coverage" / "computed"
    assert readme.latest_report(data) == computed / "2026.12.json"
    (computed / "2026.9.json").write_text("{}")  # not CalVer: ignored
    (computed / "2026.12.2.json").write_text("{}")
    assert readme.latest_report(data) == computed / "2026.12.2.json"


@pytest.mark.parametrize(
    "bad",
    [
        {**RELEASE, "status": "done"},
        {**RELEASE, "data_version": "2026-12"},
        {**RELEASE, "placewise_version": "v0.3"},
        {"data_version": "2026.12", "status": "frozen"},
    ],
)
def test_release_json_is_checked(tmp_path, bad):
    (tmp_path / "release.json").write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        readme.read_release(tmp_path / "release.json")


def test_missing_block_is_an_error(data, capsys):
    (data / "README.md").write_text("# no blocks\n")
    assert cli.main(["map", "--data", str(data)]) == 2
    assert "no <!-- release:begin" in capsys.readouterr().err
