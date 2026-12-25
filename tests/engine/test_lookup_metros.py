"""Metro areas and curated regions outside the US and Canada: any pack's `metros` and `regions` layers
(crates/placewise-engine, naming/regions.rs), over lookup_kit's invented world."""

import random

import pytest
from lookup_kit import CREATED, box_feature, write_world
from test_lookup_area import check

from placewise.engine import Geocoder
from placewise.packs import LayerData, write_pack

METROS = [
    # box, id, name, type, country, geonames, method, year, source
    ((0.60, -139.70, 0.90, -139.20), "fua:1", "Alpha City metro area", "functional urban area", "XA",
     "geonames:1", "derived", "2015", "ghs-fua"),
    ((0.10, -139.30, 0.40, -138.80), "fua:2", "Southby metro area", "functional urban area", "XA",
     "geonames:4", "derived", "2015", "ghs-fua"),  # its outline strays into Betaland
    ((0.10, -139.00, 0.40, -138.70), "off:3", "Zona de Beta Town", "zona metropolitana", "XB",
     "geonames:3", "", "2020", "official"),
]  # fmt: skip
REGIONS = [
    ((0.65, -139.55, 0.80, -139.40), "region:docks", "The Docks", "vernacular", "XA"),
    ((0.00, -140.00, 1.00, -139.00), "region:mainland", "The Mainland", "vernacular", "XA"),
]
FIELDS = ("id", "name", "type", "country", "geonames", "method", "year", "source")


def layer(name, rows, fields):
    columns = {f: [r[1 + i] for r in rows] for i, f in enumerate(fields)}
    return LayerData(name, "polygon", columns, ("x",), features=[box_feature(*r[0], r[1]) for r in rows])


@pytest.fixture(scope="module")
def geo(tmp_path_factory):
    out = tmp_path_factory.mktemp("metros")
    about = {"kind": "metros", "covers": ["XA", "XB"], "requires": ["world"]}
    metros = layer("metros", METROS, FIELDS)
    regions = layer("regions", REGIONS, ("id", "name", "kind", "country"))
    packs = [
        write_world(out),
        write_pack(out, "world-metro", "2026.11", [metros], created=CREATED, about=about),
        write_pack(out, "world-regions", "2026.11", [regions], created=CREATED, about=about),
    ]
    return Geocoder(packs=packs)


def named(geo, lat, lon):
    return [p.id for p in geo.lookup(lat, lon).regions]


def test_every_region_holding_the_point_smallest_first(geo):
    assert named(geo, 0.75, -139.5) == ["region:docks", "fua:1", "region:mainland"]
    assert named(geo, 0.95, -139.5) == ["region:mainland"]
    assert named(geo, 2.25, -139.75) == []  # another country, in no region


def test_a_modelled_area_says_so_and_an_official_one_does_not(geo):
    r = geo.lookup(0.85, -139.25)
    metro = r.regions[0]
    assert (metro.id, metro.kind, metro.type, metro.source) == (
        "fua:1", "region", "functional urban area", "ghs-fua",
    )  # fmt: skip
    assert metro.codes["method"] == "derived" and metro.codes["year"] == "2015"
    assert metro.codes["geonames"] == "geonames:1"
    assert r.sources["regions"] == "world-metro/metros:derived"
    r = geo.lookup(0.25, -138.9)
    assert [p.id for p in r.regions] == ["off:3"]
    assert "method" not in r.regions[0].codes
    assert r.sources["regions"] == "world-metro/metros:polygon"


def test_an_outline_over_a_border_answers_only_its_own_country(geo):
    assert "fua:2" in named(geo, 0.25, -139.1)
    assert named(geo, 0.25, -138.95) == ["off:3"]  # both outlines hold it; it is Betaland
    assert named(geo, 0.25, -139.005)[0] == "fua:2"


def test_an_area_is_in_a_region_only_when_every_point_is(geo):
    rng = random.Random("metros")
    split = 0
    for y, x in ((0.60, -139.5), (0.75, -139.40), (0.25, -139.0), (0.75, -139.45), (0.05, -139.5)):
        for _ in range(15):
            lat, lon = y + rng.uniform(-0.05, 0.05), x + rng.uniform(-0.05, 0.05)
            a = check(geo, (lat - 0.02, lon - 0.02, lat + 0.02, lon + 0.02), 120, rng)
            split += "regions" in a.straddles
    assert 0 < split < 75
    whole = geo.lookup_area(0.70, -139.52, 0.72, -139.48)
    assert "regions" not in whole.straddles and len(whole.result.regions) == 3
    assert "regions" in geo.lookup_area(0.88, -139.5, 0.92, -139.48).straddles
