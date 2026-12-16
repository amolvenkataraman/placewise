"""The worldview dataset (placewise-data datasets/worldviews, data#8) against the real packs: every
area, unit, admin-1 and water id is one the world and world-water packs carry, every view is the
world pack's, and each view's answer agrees with Natural Earth's column unless the entry records
Natural Earth's code (a world pack built before packbuild.offshore_islands, data 2026.11, lacks
the admin-1 units it draws from country packs: Matsu's `iso:TW-LIE`). And the worldview tables
compiled into the engine (crates/placewise-engine/data/worldviews.pw) are the dataset's, byte for
byte. Skipped without the packs or a placewise-data checkout."""

from functools import cache

import pytest
from e2e_kit import require_packs

from packbuild import offshore_islands, worldviews
from packbuild.worldviews import PackIds, Register, check, tables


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


# admin-1 units the world build draws from a country pack, which older world packs lack
DRAWN = (offshore_islands.LIENCHIANG,)


def test_the_dataset_is_valid_against_the_packs():
    docs, register = _dataset()
    packs = _packs()
    problems = check(docs, register, packs)
    older = [i for i in DRAWN if i not in packs.admin1]
    assert [p for p in problems if p not in older_ok(older)] == []


def older_ok(ids):
    """The problems a world pack predating packbuild.offshore_islands has with these ids."""
    return {f"subdivisions.json {i}: not an admin-1 id of the world pack" for i in ids}


def test_the_engine_carries_the_datasets_tables(tmp_path):
    """Regenerate with: python -m packbuild.worldviews builtin"""
    docs, register = _dataset()
    assert check(docs, register) == []
    out = tmp_path / "worldviews.pw"
    tables.write_builtin(tables.compile_tables(docs), out, tables.dataset_hashes())
    assert out.read_bytes() == (worldviews.datasets.REPO / tables.BUILTIN).read_bytes()
