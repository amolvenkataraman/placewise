"""The compiled engine's fixed values (crates/placewise-engine, consts.rs) equal placewise.constants,
and its default curated and naming tables equal those placewise hands it."""

import importlib

import pytest

from placewise import _core


@pytest.mark.parametrize("name", sorted(_core.engine_constants()))
def test_engine_constant_matches_python(name):
    path, _, item = name.partition("[")  # "naming.USA_LAYERS[county]": an entry of a dict
    module, _, attr = path.rpartition(".")
    expected = getattr(importlib.import_module(f"placewise.constants.{module}"), attr)
    if item:
        expected = expected[item.rstrip("]")]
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


def test_engine_default_naming_tables_match_python():
    from placewise.engine.naming import tables

    python = tables()
    python.pop("ind_aliases")  # read from constants.countries.ind, which Rust doesn't copy
    got = _core.engine_naming_defaults()
    got["cgndb_sublocality_km"] = [tuple(x) for x in got["cgndb_sublocality_km"]]
    assert got == python
