"""packbuild.drawn: the vote, the cells and the outlines, on made-up towns. No network."""

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("pyarrow")

from packbuild.drawn.map import blocks, cells, outline, threshold
from packbuild.drawn.names.link import NONE, Towns
from packbuild.drawn.names.vote import Evidence

GRID = cells.Grid.at(10.0)


def two_towns(n=4000, seed=5):
    """Points over a 0.2 degree square: west of 20.1 town 0, east of it town 1."""
    rng = np.random.Generator(np.random.PCG64(seed))
    lat, lon = 10.0 + 0.2 * rng.random(n), 20.0 + 0.2 * rng.random(n)
    towns = Towns(
        ["a", "b"], ["A", "B"], np.array([10.1, 10.1]), np.array([20.05, 20.15]), np.array([8.0, 8.0])
    )
    return lat, lon, (lon >= 20.1).astype(np.int64), towns


def one_part(lat, lon):
    inside = (lat > 9.9) & (lat < 10.3) & (lon > 19.9) & (lon < 20.3)
    return np.where(inside, 0, -1)


def drawn(part=one_part):
    lat, lon, town, towns = two_towns()
    evidence = Evidence(lat, lon, town, towns, part=part(lat, lon))
    built = cells.build(GRID, lat, lon, 1.0, lambda y, x: evidence.vote(y, x, part(y, x)).town, part)
    return cells.tidy(built)


def test_a_vote_finds_the_town_and_ignores_a_stray_text():
    lat, lon, town, towns = two_towns()
    town[np.argmin(np.hypot(lat - 10.1, lon - 20.02))] = 1
    vote = Evidence(lat, lon, town, towns).vote([10.1, 10.1], [20.02, 20.18])
    assert vote.town.tolist() == [0, 1]
    assert vote.share[1] == 1.0 and vote.share[0] < 1.0


def test_a_vote_never_crosses_a_higher_border():
    lat, lon, town, towns = two_towns()
    part = (lon >= 20.05).astype(np.int64)
    vote = Evidence(lat, lon, town, towns, part=part).vote([10.1], [20.09], [0])
    assert vote.town.tolist() == [0]  # asked from part 0, whose points are all town 0's
    assert Evidence(lat, lon, town, towns, part=part).vote([10.1], [20.0], [7]).town.tolist() == [NONE]


def test_cells_are_fine_only_along_borders():
    r, c, s, owner = drawn().leaves()
    assert set(owner.tolist()) == {0, 1, cells.NOBODY} or set(owner.tolist()) == {0, 1}
    deep = (c * GRID.step_lon > 20.02) & ((c + s) * GRID.step_lon < 20.07) & (r * cells.STEP > 10.03) \
        & ((r + s) * cells.STEP < 10.17)  # fmt: skip
    assert (s[deep] == 8).all() and (s == 1).any()


def test_outlines_share_their_border_without_gap_or_overlap():
    shapes = outline.features(drawn(), lambda o: f"t{o}")
    rng = np.random.Generator(np.random.PCG64(1))
    lat, lon = 10.01 + 0.18 * rng.random(5000), 20.01 + 0.18 * rng.random(5000)
    held = np.stack([np.asarray(shapes[t].contains(lat, lon)) for t in (0, 1)])
    assert (held.sum(0) == 1).all()
    clear = np.abs(lon - 20.1) > 0.005
    assert (held[1][clear] == (lon[clear] > 20.1)).all()


def test_no_outline_crosses_the_higher_border():
    def part(lat, lon):
        return np.where(one_part(lat, lon) < 0, -1, (np.asarray(lon) >= 20.0701).astype(np.int64))

    built = drawn(part)
    _, c, s, owner = built.leaves()
    west, east = c * GRID.step_lon, (c + s) * GRID.step_lon
    assert (owner[(west < 20.0701) & (east > 20.0701)] == cells.NOBODY).all()


def test_drawing_twice_gives_the_same_corners():
    a, b = (outline.rings(drawn()) for _ in range(2))
    assert len(a) == len(b)
    for x, y in zip(a, b, strict=True):
        assert x[0] == y[0] and (x[1] == y[1]).all() and (x[2] == y[2]).all()


def test_cells_that_touch_at_a_corner_are_two_rings():
    keys = [np.zeros(0, dtype=np.int64)] * 3 + [cells._key(np.array([0, 0, 1, 1]), np.array([0, 1, 0, 1]))]
    owners = [np.zeros(0, dtype=np.int64)] * 3 + [np.array([0, 1, 1, 0])]
    found = outline.rings(cells.Cells(GRID, keys, owners))
    assert [(o, len(r)) for o, r, _ in found] == [(0, 4), (0, 4), (1, 4), (1, 4)]


def test_specks_go_to_what_surrounds_them():
    row, col = (a.ravel() for a in np.meshgrid(np.arange(20), np.arange(20), indexing="ij"))
    owner = np.where((row == 9) & (col == 9), 1, 0)
    keys = [np.zeros(0, dtype=np.int64)] * 3 + [cells._key(row, col)]
    built = cells.Cells(GRID, keys, [np.zeros(0, dtype=np.int64)] * 3 + [owner])
    assert (cells.tidy(built).leaves()[3] == 0).all()


def test_the_threshold_draws_only_kinds_of_answers_that_are_right_enough():
    lat, lon, town, towns = two_towns(6000)
    rng = np.random.Generator(np.random.PCG64(9))
    noisy = lat > 10.1  # the northern half's texts are half nonsense
    town = np.where(noisy & (rng.random(len(lat)) < 0.5), 1 - town, town)
    squares = lat, lon, np.ones(len(lat))
    sample = threshold.withheld(lat, lon, town, lambda k: Evidence(lat[k], lon[k], town[k], towns), squares)
    table = threshold.learn(sample)
    kept = table.drawn(sample.vote)
    right = sample.vote.town == sample.truth
    assert right[kept].mean() >= 0.94 > right.mean()
    assert kept[lat[sample.rows] < 10.09].mean() > 0.8 and kept[lat[sample.rows] > 10.11].mean() < 0.2


def test_withheld_blocks_are_whole():
    lat, lon, _, _ = two_towns()
    number = blocks.number(*blocks.of(lat, lon, 3.0))
    fold = blocks.fold(number)
    for n in np.unique(number)[:50]:
        assert len(np.unique(fold[number == n])) == 1


@pytest.fixture
def drawing():
    from packbuild.drawn import draw

    lat, lon, town, towns = two_towns()
    points = draw.Points(lat, lon, town, towns, one_part(lat, lon))
    squares = lat, lon, np.ones(len(lat))
    table, sample = draw.learn(points, squares)
    return draw.draw(points, table, sample, GRID, one_part, lambda r: f"drawn:XX:{r}"), squares


def test_a_drawing_says_it_is_derived_and_how_right_it_is(drawing, tmp_path):
    from packbuild.drawn import packs
    from placewise.packs import open_pack

    layer = packs.layer(drawing[0], "XX", "towns", also=("naturalearth",))
    assert layer.columns["method"] == ["derived", "derived"]
    assert all(isinstance(a, str) and 90 <= float(a) <= 100 for a in layer.columns["accuracy"])
    path = packs.write(tmp_path / "a", "xx-towns", "2026.12", [layer], [])
    again = packs.write(tmp_path / "b", "xx-towns", "2026.12", [layer], [])
    assert path.read_bytes() == again.read_bytes()
    towns = open_pack(path)["municipalities"]
    names = towns.column("name").tolist()
    assert [names[r] for r in towns.query(np.array([10.1, 10.1]), np.array([20.03, 20.17]))] == ["A", "B"]


def test_a_drawn_pack_is_released_only_with_its_evidence_locked(drawing, tmp_path, monkeypatch):
    import pyarrow as pa
    import pyarrow.parquet as pq

    from packbuild import lockfile
    from packbuild.drawn import packs

    evidence, people = tmp_path / "places-HU.parquet", tmp_path / "people-HU.npz"
    pq.write_table(pa.table({"kind": ["place", "place"]}), evidence)
    np.savez(people, lat=[47.5])
    rows = packs.inputs("HU", [evidence], people)
    assert [(r["source"], r["file"], r["parts"]) for r in rows] == [
        ("overture-places", "extract/places-HU.parquet", ["HUN"]),
        ("ghsl-pop", "squares/people-HU.npz", ["HUN"]),
    ]
    layer = packs.layer(drawing[0], "HU", "towns")
    packs.write(tmp_path, "hu-towns", "2026.12", [layer], rows)
    pack = tmp_path / "schema2" / "hu-towns-2026.12"
    locked = [{**r, "archived": True} for r in rows]
    assert lockfile.release_problems(pack, locked) == []
    assert "does not accept" in lockfile.release_problems(pack, locked[:1])[0]  # the people aren't locked
    pq.write_table(pa.table({"town": ["Buda"]}), evidence)
    with pytest.raises(ValueError, match="no kind column"):
        packs.inputs("HU", [evidence], people)


def test_polygons_are_written_in_lon_lat(drawing, tmp_path):
    import pyarrow.parquet as pq

    from packbuild.drawn import packs

    table = pq.read_table(
        packs.write_polygons(tmp_path / "towns.parquet", drawing[0], "XX", "towns")
    ).to_pylist()
    assert [r["name"] for r in table] == ["A", "B"]
    first = np.frombuffer(table[0]["geometry"], "<f8", 2, offset=9 + 9 + 4)
    assert 19.9 < first[0] < 20.3 and 9.9 < first[1] < 10.3


def test_countryside_takes_ground_but_is_never_drawn():
    from packbuild.drawn import draw

    lat, lon, town, towns = two_towns()
    points = draw.Points(lat, lon, town, towns, one_part(lat, lon), never=1)
    squares = lat, lon, np.ones(len(lat))
    table, sample = draw.learn(points, squares)
    made = draw.draw(points, table, sample, GRID, one_part, str)
    assert list(made.features) == [0]
    assert made.owner_at(np.array([10.1]), np.array([20.15])).tolist() == [cells.NOBODY]


def test_measuring_withholds_what_it_asks_about(drawing):
    from packbuild.drawn import measure

    made, squares = drawing
    tested, _ = measure.test(made.points, squares, GRID, one_part, str, 1.0)
    right = tested.town == made.points.names[tested.rows]
    result = measure.summary(tested, right)
    assert result["points"] == len(tested.rows) and result["right_where_drawn"] > 0.9
    low, high = measure.spread(tested, right, made.points.lat[tested.rows], made.points.lon[tested.rows])
    assert low <= result["right_where_drawn"] <= high


def test_polygons_carry_the_linked_city_s_other_names(drawing, tmp_path):
    import pyarrow.parquet as pq

    from packbuild.drawn import packs

    first = drawing[0].points.units.ids[0]
    path = packs.write_polygons(tmp_path / "t.parquet", drawing[0], "XX", "towns", {first: ["b", "a"]})
    names = pq.read_table(path)["names"].to_pylist()
    assert ["a", "b"] in names and all(isinstance(n, list) for n in names)
