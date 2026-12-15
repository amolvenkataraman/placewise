"""The compiled reader (placewise._core) on the real packs: every layer's ids as the Python
reader reads them, and polygon queries that agree with it off the edges.

Skipped when a pack isn't built.
"""

import numpy as np
import pytest
from e2e_kit import require_packs

from placewise import _core
from placewise.packs import open_pack

PACKS = ("world", "usa", "can", "ind", "world-postal")


@pytest.mark.parametrize("name", PACKS)
def test_ids_of_every_layer(name):
    (path,) = require_packs(name)
    pack, core = open_pack(path), _core.Pack(str(path))
    for layer in pack:
        assert core.ids(layer.name) == layer.column("id").tolist(), layer.name


def test_verify_the_world_pack():
    (path,) = require_packs("world")
    _core.Pack(str(path)).verify()


def test_queries_agree_with_query_all_and_contains():
    (path,) = require_packs("world")
    layer = open_pack(path)["countries"]
    rng = np.random.default_rng(1)
    lat, lon = rng.uniform(-90, 90, 20_000), rng.uniform(-180, 180, 20_000)
    first = layer.query(lat, lon)
    point, feature = layer.query_every(lat, lon)
    for i in rng.choice(len(lat), 200, replace=False).tolist():
        every = layer.query_all(lat[i], lon[i])
        assert every == feature[point == i].tolist()
        assert first[i] == (every[0] if every else -1)
    assert layer.contains(lat, lon, first)[first >= 0].all()
