"""The worldview dataset (placewise-data datasets/worldviews, data#8) against the real packs: every
area, unit, admin-1 and water id is one the world and world-water packs carry, every view is the
world pack's, and each view's answer agrees with Natural Earth's column unless the entry records
Natural Earth's code. And where the engine's curated tables (placewise.constants.worldviews) and the
dataset disagree today: the differences placewise#20 resolves, listed so a new one fails here.
Skipped without the packs or a placewise-data checkout."""

from functools import cache

import pytest
from e2e_kit import require_packs

from packbuild import worldviews
from packbuild.worldviews import PackIds, Register, check, constants_drift


@cache
def _dataset():
    if not worldviews.path("areas").is_file():
        pytest.skip(f"no worldview dataset at {worldviews.path('areas').parent}")
    if not worldviews.register_index.default_path().is_file():
        pytest.skip(f"no decision register at {worldviews.register_index.default_path()}")
    return worldviews.load(), Register.load()


@cache
def _packs():
    world, water = require_packs("world", "world-water")
    return PackIds.read(world, water)


def test_the_dataset_is_valid_against_the_packs():
    docs, register = _dataset()
    assert check(docs, register, _packs()) == []


# what the engine answers today and the dataset changes: (table, key) -> (today, dataset)
KNOWN_DRIFT = {
    # 0009: no view-specific name for Azad Kashmir in IN; today's "Pakistan-occupied Kashmir" is
    # a characterising term (0001 rule 7)
    ("VIEW_AREA_NAMES", "IN Azad Kashmir"): ("Pakistan-occupied Kashmir", None),
    # 0003 / 0049: India's disputed areas are flagged like everyone's
    ("UNFLAGGED_HOLDERS", "IND"): "not flagged",
}


def test_the_engine_tables_differ_from_the_dataset_only_where_known():
    docs, _ = _dataset()
    packs = _packs()
    drift = constants_drift(docs, {r["name"]: i for i, r in packs.areas.items()})
    found = {(t, k): (today, data) for t, k, today, data in drift}
    assert set(found) == set(KNOWN_DRIFT), found
    assert (
        found[("VIEW_AREA_NAMES", "IN Azad Kashmir")] == KNOWN_DRIFT[("VIEW_AREA_NAMES", "IN Azad Kashmir")]
    )
    assert found[("UNFLAGGED_HOLDERS", "IND")][0] == "not flagged"
