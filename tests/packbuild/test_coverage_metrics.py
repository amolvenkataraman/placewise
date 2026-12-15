"""The coverage metrics (packbuild.coverage.metrics) on synthetic grids with known answers."""

import numpy as np
import pytest

from packbuild.coverage.metrics import Agreement, Sums, feature_shares, share

# a 4 x 4 grid, read row by row: country 0 (A) on the left half, country 1 (B) on the right,
# one cell of the bottom-right corner in no country (-1)
COUNTRY = np.array([
    [0, 0, 1, 1],
    [0, 0, 1, 1],
    [0, 0, 1, 1],
    [0, 0, 1, -1],
]).ravel()  # fmt: skip
PEOPLE = np.array([
    [10, 0, 5, 5],
    [10, 0, 5, 5],
    [0, 0, 0, 0],
    [20, 0, 0, 7],
], dtype=float).ravel()  # fmt: skip
AREA = np.ones(16)
# key 0 present on the top two rows, key 1 on the left column only
PRESENT = np.zeros((16, 2), dtype=bool)
PRESENT[:8, 0] = True
PRESENT[[0, 4, 8, 12], 1] = True


def test_share_is_none_where_the_denominator_is_zero():
    assert share(1, 4) == 0.25
    assert share(0, 0) is None
    assert share(np.array([1.0, 2.0]), np.array([2.0, 0.0])).tolist() == [0.5, None]


def test_population_weighted_share_per_country():
    pop = Sums(groups=2, keys=2)
    pop.add(COUNTRY, PEOPLE, PRESENT)
    shares = pop.shares()
    # A: 40 people, 20 in the top rows, all 40 in the left column
    assert shares[0].tolist() == [0.5, 1.0]
    # B: 20 people, all in the top rows, none in the left column
    assert shares[1].tolist() == [1.0, 0.0]
    # in no country: 7 people, neither key
    assert shares[2].tolist() == [0.0, 0.0]
    total, present = pop.world()
    assert total == 67 and present.tolist() == [40, 40]


def test_area_weighted_share_and_an_empty_country_is_unmeasured():
    area = Sums(groups=3, keys=2)  # group 2 holds no cell
    area.add(COUNTRY, AREA, PRESENT)
    shares = area.shares()
    assert shares[0].tolist() == [0.5, 0.5]  # 8 cells, 4 in the top rows, 4 in the left column
    assert shares[1].tolist() == [4 / 7, 0.0]  # 7 cells, 4 in the top rows
    assert shares[2].tolist() == [None, None]
    assert shares[3].tolist() == [0.0, 0.0]  # the cell in no country


def test_batches_add_up_to_the_whole():
    whole, parts = Sums(2, 2), Sums(2, 2)
    whole.add(COUNTRY, PEOPLE, PRESENT)
    for part in np.array_split(np.arange(16), 3):
        parts.add(COUNTRY[part], PEOPLE[part], PRESENT[part])
    assert np.allclose(whole.present, parts.present) and np.allclose(whole.total, parts.total)


def test_moving_cells_to_another_country_equals_counting_them_there():
    # a worldview puts the top-right 2 x 2 block (B) in A: moving those cells from the de facto sums
    # must give what counting the view's countries from scratch gives
    view = COUNTRY.copy()
    moved = np.array([2, 3, 6, 7])
    view[moved] = 0
    direct = Sums(2, 2)
    direct.add(view, PEOPLE, PRESENT)
    shifted = Sums(2, 2)
    shifted.add(COUNTRY, PEOPLE, PRESENT)
    shifted.subtract(COUNTRY[moved], PEOPLE[moved], PRESENT[moved])
    shifted.add(view[moved], PEOPLE[moved], PRESENT[moved])
    assert np.allclose(direct.present, shifted.present) and np.allclose(direct.total, shifted.total)
    assert direct.shares()[0].tolist() == [40 / 60, 40 / 60]


def test_feature_count_share_per_country_and_overall():
    country = ["A", "A", "A", "B", ""]
    named = [True, False, True, True, False]
    out = feature_shares(country, named)
    assert out["A"] == (3, 2, pytest.approx(2 / 3))
    assert out["B"] == (1, 1, 1.0)
    assert out[""] == (1, 0, 0.0)
    assert out["*"] == (5, 3, 0.6)


def test_reference_agreement_counts_a_missing_answer_as_a_disagreement():
    agreement = Agreement(groups=1)
    group = np.zeros(5, dtype=np.int64)
    weights = np.column_stack([[10, 20, 30, 40, 50], [1, 1, 1, 1, 1], [1, 1, 1, 1, 1]])
    subject = ["X", "Y", None, "Z", "Z"]
    reference = ["X", "X", "X", "Z", None]  # the last cell: the reference doesn't answer
    agreement.add(group, weights, subject, reference)
    population, area, cells = agreement.shares()[0]
    assert population == pytest.approx((10 + 40) / (10 + 20 + 30 + 40))
    assert area == cells == pytest.approx(2 / 4)
    assert agreement.shares()[1].tolist() == [None, None, None]  # no cell in no group


def test_eez_is_a_declared_mask_waiting_for_a_source():
    from packbuild.coverage.metrics import EEZ, LAND, MASKS

    assert MASKS[LAND] and MASKS[EEZ] is None
