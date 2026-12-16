"""The worldview dataset (placewise-data datasets/worldviews, data#8) against the real packs: every
area, unit, admin-1 and water id is one the world and world-water packs carry, every view is the
world pack's, and each view's answer agrees with Natural Earth's column unless the entry records
Natural Earth's code. And the worldview tables compiled into the engine
(crates/placewise-engine/data/worldviews.pw) are the dataset's, byte for byte. Skipped without the
packs or a placewise-data checkout."""

from functools import cache

import pytest
from e2e_kit import require_packs

from packbuild import worldviews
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


def test_the_dataset_is_valid_against_the_packs():
    docs, register = _dataset()
    assert check(docs, register, _packs()) == []


def test_the_engine_carries_the_datasets_tables(tmp_path):
    """Regenerate with: python -m packbuild.worldviews builtin"""
    docs, register = _dataset()
    assert check(docs, register) == []
    out = tmp_path / "worldviews.pw"
    tables.write_builtin(tables.compile_tables(docs), out, tables.dataset_hashes())
    assert out.read_bytes() == (worldviews.datasets.REPO / tables.BUILTIN).read_bytes()
