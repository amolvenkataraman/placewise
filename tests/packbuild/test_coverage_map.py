"""placewise-data's README map: the grade (packbuild.coverage.grade), the map
(packbuild.coverage.worldmap) and the banner, README blocks and --check (packbuild.coverage.readme)."""

import json
import math

import pytest

from packbuild.coverage import __main__ as cli
from packbuild.coverage import readme, worldmap
from packbuild.coverage.grade import THRESHOLD, Grade, grade, grades


def shares(a1=1.0, a2=0.0, a3=0.0, local=None, a0=1.0):
    out = {"admin0:*": a0, "admin1:*": a1, "admin2:*": a2, "admin3:*": a3}
    for level, value in (local or {}).items():
        out[f"admin{level}:local"] = value
    return out


@pytest.mark.parametrize(
    ("population_share", "expected"),
    [
        (None, Grade(None)),
        ({}, Grade(None)),
        (shares(a0=None), Grade(None)),
        (shares(a1=0.5), Grade(0)),
        (shares(a1=0.0, a0=0.2), Grade(0)),  # the bottom grade holds whatever a country has
        (shares(), Grade(1)),
        (shares(a2=THRESHOLD), Grade(2)),  # the threshold itself counts
        (shares(a2=0.8999), Grade(1)),
        (shares(a2=1.0, a3=0.95), Grade(3)),
        (shares(a1=0.5, a2=1.0, a3=1.0), Grade(0)),  # every level above must reach it too
        (shares(a2=1.0, a3=None), Grade(2)),
        (shares(a2=1.0, local={1: 1.0, 2: 0.5}), Grade(2, local=False)),  # local at the graded level
        (shares(a2=1.0, local={2: 0.92}), Grade(2, local=True)),
        (shares(a1=0.1, local={0: 1.0}), Grade(0, local=True)),
    ],
)
def test_grade(population_share, expected):
    assert grade(population_share) == expected


def test_grades_reads_de_facto_and_skips_unclaimed():
    doc = report_doc({"FR": shares(), "-": shares(), "VA": None})
    assert grades(doc) == {"FR": Grade(1), "VA": Grade(None)}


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


def report_doc(countries, version="2026.12", computed="2026-12-15"):
    return {
        "data_version": version,
        "computed": computed,
        "grid": {"block": 5},
        "worldviews": {
            "de_facto": {
                "countries": {
                    c: (None if s is None else {"population_share": s}) for c, s in countries.items()
                }
            }
        },
    }


DOC = report_doc({"FR": shares(), "US": shares(a2=1.0, local={2: 0.99}), "VA": None})


def test_render_is_deterministic_and_reads_back():
    svg = worldmap.render(COUNTRIES, DOC, RELEASE)
    assert svg == worldmap.render(list(COUNTRIES), json.loads(json.dumps(DOC)), dict(RELEASE))
    assert worldmap.parse_outline(svg) == COUNTRIES
    assert worldmap.render(worldmap.parse_outline(svg), DOC, RELEASE) == svg
    assert 'id="c-US" data-name="United States &lt;of America&gt;" class="g2 l"' in svg
    assert 'id="c-FR" data-name="France" class="g1"' in svg
    assert 'class="na"' in svg
    assert "<title>France (FR): admin 1 (states, provinces). People covered: admin 1 100.0%" in svg
    assert "data 2026.12, computed 2026-12-15, 5 km cells" in svg
    assert "Targeted release: data 2026.12 for placewise 0.3.0 (in progress)" in svg


def test_counts():
    assert worldmap.counts(COUNTRIES, grades(DOC)) == {(1, False): 1, (2, True): 1, (None, False): 1}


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
    (computed / "2026.11.1.json").write_text(json.dumps(report_doc({"FR": None}, "2026.11.1")))
    (computed / "2026.12.json").write_text(json.dumps(DOC))
    (computed / "admin2-sources.json").write_text("{}")
    (tmp_path / "README.md").write_text(README)
    (tmp_path / "coverage" / "map.svg").write_text(
        worldmap.render(COUNTRIES, DOC, {**RELEASE, "status": "frozen"})
    )
    return tmp_path


def test_map_command_writes_then_checks(data, capsys):
    assert cli.main(["map", "--data", str(data), "--check"]) == 1  # README blocks and map status stale
    assert "stale: coverage/map.svg, README.md" in capsys.readouterr().err
    assert cli.main(["map", "--data", str(data)]) == 0
    assert cli.main(["map", "--data", str(data), "--check"]) == 0
    text = (data / "README.md").read_text()
    assert text.startswith("<!-- release:begin (generated by `python -m packbuild.coverage map`")
    assert "**Targeted release: data 2026.12 for placewise 0.3.0** (in progress: not released yet)" in text
    assert "](coverage/map.svg)" in text and "coverage/computed/2026.12.json" in text
    assert "| admin 2 (counties, districts) | 1 | 1 |" in text and text.endswith("old\n") is False
    assert text.rstrip().endswith("Rest.")
    svg = (data / "coverage" / "map.svg").read_text()
    assert worldmap.parse_outline(svg) == COUNTRIES

    (data / "release.json").write_text(json.dumps({**RELEASE, "status": "published"}))
    assert cli.main(["map", "--data", str(data), "--check"]) == 1
    (data / "release.json").write_text(json.dumps(RELEASE))
    (data / "coverage" / "computed" / "2026.12.1.json").write_text(
        json.dumps({**DOC, "data_version": "2026.12.1"})
    )
    assert cli.main(["map", "--data", str(data), "--check"]) == 1  # a newer report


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
