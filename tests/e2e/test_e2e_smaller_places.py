"""Places people name that lie inside a town's borders (docs/naming.md, "Municipal units"): the town
is the locality, and the place stays in the answer and first in its label. On packs that mark the
country's municipal units; skipped where the pack at hand has none yet."""

import pytest
from e2e_kit import english, require_packs

from placewise.constants import naming
from placewise.engine import Geocoder
from placewise.model import Relation
from placewise.packs import open_pack

LEVELS = (naming.ADMIN2_LAYER, naming.ADMIN3_LAYER, naming.ADMIN4_LAYER)
PLACES = [
    # pack, lat, lon, the place, its town
    ("western-asia", 38.6431, 34.8289, "Göreme", "Nevşehir"),
    ("tha", 12.9276, 100.8771, "Pattaya", "Bang Lamung"),
    ("tha", 7.8961, 98.2965, "Patong", "Kathu"),
    ("jpn", 35.0094, 135.6668, "Arashiyama", "Kyoto"),
    ("jpn", 34.2960, 132.3198, "Miyajima", "Hatsukaichi"),
    ("phl-municipal", 11.9674, 121.9248, "Balabag", "Malay"),
    ("idn-municipal", -8.3500, 116.0400, "Gili Trawangan", "Pemenang"),
    ("ita-municipal", 45.4586, 12.3527, "Murano", "Venice"),
    ("ita-municipal", 45.4853, 12.4167, "Burano", "Venice"),
    ("ita-municipal", 45.4940, 12.2420, "Mestre", "Venice"),
    ("ita-municipal", 45.4170, 12.3680, "Lido di Venezia", "Venice"),
    ("ita-municipal", 41.7320, 12.2770, "Lido di Ostia", "Rome"),
    ("ita-municipal", 41.1370, 9.5350, "Porto Cervo", "Arzachena"),
    ("esp-municipal", 39.5110, 2.5350, "Magaluf", "Calvià"),
    ("esp-municipal", 27.7600, -15.5870, "Maspalomas", "San Bartolomé de Tirajana"),
    ("esp-municipal", 28.7390, -13.8690, "Corralejo", "La Oliva"),
    ("southern-europe", 39.6300, -8.6720, "Fátima", "Ourém"),
    ("southern-europe", 42.5820, 18.2170, "Cavtat", "Konavle"),
    ("mex", 23.4480, -110.2230, "Todos Santos", "La Paz"),
]


def marked(pack):
    """Whether any layer of a pack marks municipal units."""
    layers = [pack[name] for name in LEVELS if name in pack.layers]
    return any(naming.MUNICIPAL_FIELD in layer.fields for layer in layers)


@pytest.mark.parametrize(("pack", "lat", "lon", "place", "town"), PLACES)
def test_the_place_people_name_stays_in_the_answer(pack, lat, lon, place, town):
    world, towns, path = require_packs("world", "world-towns", pack)
    if not marked(open_pack(path)):
        pytest.skip(f"{path.name} marks no municipal units")
    r = Geocoder(packs=[world, towns, path], settings=english()).lookup(lat, lon)
    assert (r.sublocality.name_en or r.sublocality.name) == place
    assert r.locality.name_en == town or r.locality.name == town or town in r.locality.aliases
    assert r.sources["sublocality"].endswith(":score")
    assert r.matches["sublocality"].relation is Relation.NEAR  # a point, not a border
    # Pemenang's city is a regency, whose name people write rather than the district's
    then = "locality" if r.city == r.locality else "city"
    assert [p.field for p in r.label_parts[:2]] == ["sublocality", then]


@pytest.mark.parametrize(
    ("pack", "lat", "lon", "unit", "city"),
    [
        ("idn-municipal", -6.9147, 107.6098, "Sumur Bandung", "Bandung"),
        ("idn-municipal", -7.2575, 112.7521, "Genteng", "Surabaya"),
        ("pak-municipal", 24.8560, 67.0270, "Saddar Town", "Karachi"),
        ("western-asia", 40.7680, 30.3560, "Serdivan", "Adapazarı"),
        ("nld-municipal", 51.8870, 4.3880, "Pernis", "Rotterdam"),
        ("ecu-municipal", -0.2020, -78.4300, "Cumbayá", "Quito"),
    ],
)
def test_a_label_names_the_unit_and_the_city_it_is_a_part_of(pack, lat, lon, unit, city):
    world, towns, path = require_packs("world", "world-towns", pack)
    if not marked(open_pack(path)):
        pytest.skip(f"{path.name} marks no municipal units")
    r = Geocoder(packs=[world, towns, path], settings=english()).lookup(lat, lon)
    assert (r.locality.name, r.city.name) == (unit, city)
    assert r.label.startswith(f"{unit}, {city}, ")


@pytest.mark.parametrize(("pack", "lat", "lon"), [("tha", 7.7407, 98.7784), ("tha", 10.0956, 99.8404)])
def test_islands_the_world_pack_lacks_are_land(pack, lat, lon):  # Phi Phi, Koh Tao
    world, path = require_packs("world", pack)
    if not marked(open_pack(path)):
        pytest.skip(f"{path.name} marks no municipal units")
    r = Geocoder(packs=[world, path], settings=english()).lookup(lat, lon)
    assert r.country.name == "Thailand" and r.admin1 and r.locality
