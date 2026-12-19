"""Where the golden corpus asks: e2e literals, ring samples, the antimeridian and poles, uniform
points; and which queries, in what order (plan)."""

import pytest
from golden_kit import write_e2e, write_world

from packbuild.pack3.convert import convert
from placewise.packs import open_pack
from placewise.tools.golden import plan, points


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("packs"))


def test_e2e_points_are_float_pairs_in_range(tmp_path):
    found = points.e2e_points(write_e2e(tmp_path / "e2e"))
    assert found == [(10.75, -149.5), (10.4, -148.5), (10.9, -148.5)]


def test_search_cases_keep_their_options(tmp_path):
    cases = points.search_cases(write_e2e(tmp_path / "e2e"))
    assert cases == [("Alpha City", {}), ("Beta", {"country": "XB"})]


def test_ring_samples_lie_on_the_outline_and_either_side(world):
    found = points.ring_samples(open_pack(world)["countries"], 40)
    assert len(found) == 120
    on, left, right = found[0], found[1], found[2]
    # the first sample is on Alphaland's southern edge (lat 10), the offsets 0.001 deg either side
    assert on[0] == 10.0 and -150 < on[1] < -149
    assert sorted((left[0], right[0])) == [10 - points.OFFSET_DEG, 10 + points.OFFSET_DEG]
    assert left[1] == right[1] == on[1]
    assert all(-90 <= a <= 90 and -180 <= b <= 180 for a, b in found)


def test_edges_cover_the_antimeridian_and_poles():
    found = points.edge_points()
    assert (90.0, 0.0) in found and (-90.0, -180.0) in found and (0.0, 180.0) in found
    assert (0.0, 0.0) in found and len(found) == len(set(found))


def test_uniform_points_repeat_for_a_seed():
    a, b = points.uniform_points(1000, 7), points.uniform_points(1000, 7)
    assert a == b != points.uniform_points(1000, 8)
    assert all(-90 <= lat <= 90 and -180 <= lon <= 180 for lat, lon in a)
    assert sum(lat > 0 for lat, _ in a) == pytest.approx(500, abs=60)


def test_worldview_codes_come_from_the_disputed_areas_layer(world):
    assert points.worldview_codes(open_pack(world)) == ["XA", "XB"]


def test_plan_order_and_sizes(world, tmp_path):
    e2e = write_e2e(tmp_path / "e2e")
    built = plan.build([world], e2e, uniform=10, borders=20, disputed=4)
    heads = [(op, name, params) for op, name, params, _ in built]
    assert heads[:5] == [
        ("lookup", "e2e", {}),
        ("lookup_many", "e2e", {}),
        ("lookup_many", "e2e", {"near": False}),
        ("lookup_many", "e2e", {"worldview": "XA"}),
        ("lookup_many", "e2e", {"worldview": "XB"}),
    ]
    assert heads[-1] == ("lookup_many", "uniform", {}) and len(built[-1][3]) == 10
    assert ("find", "search", {}) in heads and ("suggest", "search", {}) in heads
    # only the world pack is here: its 20 x 0.5 border samples, 3 points each
    assert len(dict(((n, tuple(p.items())), i) for _, n, p, i in built)[("borders", ())]) == 30


def test_prefixes_cover_every_prefix_once():
    found = plan.prefixes([("Ab", {}), ("Abc", {}), ("Ab", {"country": "XB"})])
    assert found == [("A", {}), ("Ab", {}), ("Abc", {}), ("A", {"country": "XB"}), ("Ab", {"country": "XB"})]


def test_a_schema_3_pack_can_be_planned_over(world, tmp_path):
    """#41: planning reads the open pack's layers, not a directory's files."""
    packed = tmp_path / f"{world.name}.pw"
    convert(world, packed)
    e2e, sizes = write_e2e(tmp_path / "e2e"), {"uniform": 10, "borders": 20, "disputed": 5}
    ours, theirs = plan.build([packed], e2e, **sizes), plan.build([world], e2e, **sizes)
    # the packed layers hold the same rings in another order, so only the samples move along them
    assert [(*p[:3], len(p[3])) for p in ours] == [(*p[:3], len(p[3])) for p in theirs]
    assert [p for p in ours if p[1] not in ("borders", "disputed")] == [
        p for p in theirs if p[1] not in ("borders", "disputed")
    ]
