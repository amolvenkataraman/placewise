"""The compiled engine's fixed values (crates/placewise-engine, consts.rs) equal placewise.constants,
and its default curated tables equal placewise.constants.worldviews."""

import importlib

import pytest

from placewise import _core


@pytest.mark.parametrize("name", sorted(_core.engine_constants()))
def test_engine_constant_matches_python(name):
    module, _, attr = name.rpartition(".")
    expected = getattr(importlib.import_module(f"placewise.constants.{module}"), attr)
    got = _core.engine_constants()[name]
    if isinstance(expected, (frozenset, set)):
        expected = sorted(expected)
    elif isinstance(expected, tuple) and expected and isinstance(expected[0], tuple):
        expected = [list(x) for x in expected]
    elif isinstance(expected, tuple):
        expected = list(expected)
    assert got == expected


def test_engine_default_tables_match_python():
    from placewise.engine._worldview import curated

    assert _core.engine_curated_defaults() == curated()
