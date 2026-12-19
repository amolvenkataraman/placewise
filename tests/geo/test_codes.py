import pytest

from placewise.geo import codes


def test_geohash_reference_value():
    assert codes.geohash_encode(57.64911, 10.40744, precision=11) == "u4pruydqqvj"
    assert codes.geohash_encode(57.64911, 10.40744) == "u4pruydqqv"  # default precision 10 (~1 m)


def test_geohash_decode_contains_the_point():
    lat, lon, lat_err, lon_err = codes.geohash_decode("u4pruydqqvj")
    assert abs(lat - 57.64911) <= lat_err
    assert abs(lon - 10.40744) <= lon_err
    # 11 chars = 28 lon bits + 27 lat bits: both half-cells come out at 180 / 2**28 degrees
    assert lat_err == pytest.approx(180 / 2**28) and lon_err == pytest.approx(180 / 2**28)


@pytest.mark.parametrize("bad", ["u4pa", "U4P!", ""])
def test_geohash_rejects_invalid(bad):
    with pytest.raises(ValueError):
        codes.geohash_decode(bad)


def test_tile_of_a_point():
    assert codes.tile(0, 0, zoom=1) == (1, 1)
    assert codes.tile(85, -180, zoom=1) == (0, 0)
    assert codes.tile(-85, 179.999, zoom=1) == (1, 1)
    assert codes.tile(43.6426, -79.3871, zoom=14) == (4579, 5980)  # CN Tower


def test_tile_bounds():
    max_lat = 85.0511287798066
    assert codes.tile_bounds(0, 0, 0) == pytest.approx((-max_lat, -180, max_lat, 180))
    south, west, north, east = codes.tile_bounds(4579, 5980, 14)
    assert south <= 43.6426 <= north and west <= -79.3871 <= east


def test_quadkey_round_trip():
    assert codes.quadkey(3, 5, 3) == "213"  # Bing Maps documentation example
    assert codes.from_quadkey("213") == (3, 5, 3)
    with pytest.raises(ValueError):
        codes.from_quadkey("2148")


def test_geohash_keeps_an_arrays_shape():
    found = codes.geohash_encode([[57.64911], [0.0]], [[10.40744, 10.40744]], precision=4)
    assert found.shape == (2, 2) and found[0, 1] == "u4pr"


def test_what_has_no_cell_is_refused():
    for lat, lon in ((91, 0), (float("nan"), 0), (0, float("inf"))):
        for encode in (lambda *p: codes.geohash_encode(*p), lambda *p: codes.tile(*p, zoom=3)):
            with pytest.raises(ValueError, match="not a point on Earth"):
                encode(lat, lon)
    for precision in (-1, 0, 13, 300):
        with pytest.raises(ValueError, match="1 to 12"):
            codes.geohash_encode(0, 0, precision=precision)
    for x, y, zoom in ((2, 0, 1), (-1, 0, 3), (0, 0, 31), (0, 0, -1)):
        with pytest.raises(ValueError, match="no tile"):
            codes.tile_bounds(x, y, zoom)
        with pytest.raises(ValueError, match="no tile"):
            codes.quadkey(x, y, zoom)


def test_the_antimeridian_is_one_place():
    assert codes.geohash_encode(10, 180) == codes.geohash_encode(10, -180)
    assert codes.tile(10, 181, zoom=12) == codes.tile(10, -179, zoom=12)
    assert codes.tile(10, 180, zoom=12)[0] == 4095  # the map's right edge is in its last column
