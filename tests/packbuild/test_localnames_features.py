"""packbuild.localnames.features: the first-level unit a national pack states stands in for the
one its feature's point lies in when that is no unit of its country. Montréal's subdivision's box
centre lies in no province, so its names took Canada's language order, English first, instead of
Quebec's."""

import numpy as np

from packbuild.localnames import features


class _Layer:
    kind = "point"

    def __init__(self, columns, lat, lon):
        self._columns, self.lat, self.lon = columns, lat, lon
        self.fields = dict.fromkeys(columns, "str")

    def __len__(self):
        return len(self.lat)

    def column(self, name):
        return self._columns[name]


class _Areas:
    def __init__(self, rows):
        self.rows = rows

    def query(self, lat, lon):
        return np.asarray(self.rows)


def test_a_stated_province_stands_in_where_the_point_finds_none_in_the_country():
    layer = _Layer(
        {"id": ["cgndb:A", "cgndb:B", "cgndb:C"], "name": ["Montréal", "Ottawa", "Nowhere"],
         "province": ["QC", "ON", ""]},
        [45.5, 45.4, 60.0], [-73.6, -75.7, -100.0],
    )  # fmt: skip
    out = features.Features()
    spec = features.LAYERS["can/populated_places"]
    # A at sea; B's point in Maine; C states none
    countries, admin1 = _Areas([0, 0, 0]), _Areas([-1, 2, 0])
    iso_country = np.array(["CA"], dtype=object)
    iso_admin1 = np.array(["CA-NU", "CA-QC", "US-ME"], dtype=object)
    features._add_layer(
        out, "can", "populated_places", layer, spec, countries, admin1, iso_country, iso_admin1
    )
    assert out.admin1 == ["CA-QC", "CA-ON", "CA-NU"]


def test_the_points_unit_stays_where_it_is_in_the_country():
    layer = _Layer({"id": ["lgd:1"], "name": ["Cuttack"], "state_code": ["IN-OR"]}, [20.46], [85.88])
    out = features.Features()
    features._add_layer(
        out, "ind", "cities", layer, features.LAYERS["ind/cities"], _Areas([0]), _Areas([0]),
        np.array(["IN"], dtype=object), np.array(["IN-OD"], dtype=object),
    )  # fmt: skip
    assert out.admin1 == ["IN-OD"]  # the pack's IN-OR is ISO 3166-2's former code
