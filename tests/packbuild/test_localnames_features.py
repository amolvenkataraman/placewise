"""packbuild.localnames.features: the first-level unit a national pack states wins over the one
its feature's point lies in (Montréal's subdivision's box centre lies in no province, so its
names took Canada's language order, English first, instead of Quebec's)."""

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


def test_a_stated_province_wins_over_the_points():
    layer = _Layer(
        {"id": ["cgndb:A", "cgndb:B", "cgndb:C"], "name": ["Montréal", "Ottawa", "Nowhere"],
         "province": ["QC", "ON", ""]},
        [45.5, 45.4, 60.0], [-73.6, -75.7, -100.0],
    )  # fmt: skip
    out = features.Features()
    spec = features.LAYERS["can/populated_places"]
    countries, admin1 = _Areas([0, 0, 0]), _Areas([-1, 1, 0])  # A at sea, B in Quebec by error
    iso_country = np.array(["CA"], dtype=object)
    iso_admin1 = np.array(["CA-NU", "CA-QC"], dtype=object)
    features._add_layer(
        out, "can", "populated_places", layer, spec, countries, admin1, iso_country, iso_admin1
    )
    assert out.admin1 == ["CA-QC", "CA-ON", "CA-NU"]  # C states none: its point's
