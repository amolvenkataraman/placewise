"""The maths the engine relies on gives the same bits on every platform (#5): it runs in Rust,
every transcendental from the libm crate. CI runs this on x86_64 Linux and arm64 macOS (and the
Rust half, crates/placewise-pack sphere.rs, on x86_64 and aarch64 Linux); one digest for all."""

import hashlib

import numpy as np

from placewise import geo
from placewise.packs import PointIndex

DIGEST = "a4b7e37c227698315b0342c2ac837dab96ae7dc90646202d8120d2edb73857f2"


def _answers():
    """Answers to fixed inputs, made with arithmetic alone (numpy's transcendentals, or its random
    generators, could differ between platforms and change the inputs themselves)."""
    i = np.arange(3000, dtype=np.float64)
    lat1 = ((i * 0.6180339887498949) % 1.0) * 180 - 90
    lon1 = ((i * 0.7548776662466927) % 1.0) * 360 - 180
    lat2, lon2 = np.roll(lat1, 1), np.roll(lon1, 7)
    out = [
        geo.haversine(lat1, lon1, lat2, lon2),
        geo.geodesic(lat1, lon1, lat2, lon2),
        geo.initial_bearing(lat1, lon1, lat2, lon2),
        *geo.destination(lat1, lon1, lon2 + 180, np.abs(lat2) * 100),
        *geo.along(lat1, lon1, lat2, lon2, lat1 / 60),
        geo.cross_track(lat1, lon1, lat2, lon2, lon1 / 2, lat2),
        geo.along_track(lat1, lon1, lat2, lon2, lon1 / 2, lat2),
        geo.equirectangular(lat1, lon1, lat2, lon2),
    ]
    index = PointIndex(lat1[:2000], lon1[:2000])
    out.extend(index.nearest(lat2[2000:], lon2[2000:], k=3))
    return out


def test_same_bits_on_every_platform():
    h = hashlib.sha256()
    for a in _answers():
        h.update(np.ascontiguousarray(a).astype(a.dtype.newbyteorder("<")).tobytes())
    assert h.hexdigest() == DIGEST
