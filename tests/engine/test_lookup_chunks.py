"""lookup_many in chunks of distinct points: the same Results as one pass, bounded pass sizes."""

import numpy as np
import pytest
from lookup_kit import write_world

from placewise.engine import Geocoder


@pytest.fixture(scope="module")
def geo(tmp_path_factory):
    return Geocoder(packs=[write_world(tmp_path_factory.mktemp("chunks"))])


def _points(n=57, seed=7):
    rng = np.random.default_rng(seed)
    lat = rng.uniform(-0.5, 2.6, n)
    lon = rng.uniform(-140.5, -137.5, n)
    lat[10], lon[10] = lat[3], lon[3]  # a repeat across chunks
    return lat, lon


def _spied(geo, monkeypatch):
    passes, run = [], geo._run
    monkeypatch.setattr(geo, "_run", lambda lat, *args: passes.append(len(lat)) or run(lat, *args))
    return passes


def test_chunks_give_the_same_results_as_one_pass(geo, monkeypatch):
    lat, lon = _points(10_057)
    alt = np.where(np.arange(len(lat)) % 3 == 0, 5000.0, np.nan)
    lat[10_050], lon[10_050], alt[10_050] = lat[3], lon[3], alt[3]  # a repeat across passes
    passes = _spied(geo, monkeypatch)
    results = geo.lookup_many(lat, lon, altitude_m=alt)
    assert passes == [10_000, 56]  # 10,056 distinct points: at 10, the altitudes differ
    assert results[10_050] is results[3] and results[10] is not results[3]
    parts = [geo.lookup_many(lat[p], lon[p], altitude_m=alt[p]) for p in (slice(6000), slice(6000, None))]
    assert [r.to_dict() for r in results] == [r.to_dict() for part in parts for r in part]


@pytest.mark.parametrize("near", [True, False])
def test_small_batches_run_in_one_pass(geo, monkeypatch, near):
    passes = _spied(geo, monkeypatch)
    geo.lookup_many(*_points(40), near=near)
    assert passes == [39]


def test_without_near_passes_are_larger(geo, monkeypatch):
    passes = _spied(geo, monkeypatch)
    geo.lookup_many(*_points(10_057), near=False)
    assert passes == [10_056]
