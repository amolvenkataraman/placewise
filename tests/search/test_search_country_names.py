"""A country's names in the reference tables find it though no pack carries them (decision 0066:
"Taiwan, Province of China" is matched, never given as an alias nor shown)."""

import pytest

from placewise.engine import Geocoder
from placewise.packs import LayerData, NameData, write_pack
from tests.engine.lookup_kit import CREATED, box_feature

# invented ground; the ids and names are the real tables'
COUNTRIES = [
    ("iso:TW", "Taiwan", "TW", "TWN", (0, -140, 1, -139)),
    ("iso:CN", "China", "CN", "CHN", (0, -139, 1, -138)),
    ("iso:FK", "Falkland Islands", "FK", "FLK", (2, -140, 3, -139)),
]


@pytest.fixture(scope="module")
def geo(tmp_path_factory):
    columns = {
        "id": [c[0] for c in COUNTRIES],
        "name": [c[1] for c in COUNTRIES],
        "iso2": [c[2] for c in COUNTRIES],
        "iso3": [c[3] for c in COUNTRIES],
        "adm0_a3": [c[3] for c in COUNTRIES],
        "sovereign": [c[1] for c in COUNTRIES],
    }
    layer = LayerData(
        "countries", "polygon", columns, ("synthetic",),
        features=[box_feature(*c[4], fid=c[0]) for c in COUNTRIES], types=dict.fromkeys(columns, "str"),
    )  # fmt: skip
    rows = [(c[1], "countries", i, "country", 0.9, "official") for i, c in enumerate(COUNTRIES)]
    rows += [(c[0], "countries", i, "country", 0.9, "code") for i, c in enumerate(COUNTRIES)]
    names = NameData.from_rows(rows)
    out = tmp_path_factory.mktemp("countries")
    return Geocoder(packs=[write_pack(out, "world", "2026.11", [layer], created=CREATED, names=names)])


@pytest.mark.parametrize(
    ("text", "country"),
    [
        ("Taiwan, Province of China", "iso:TW"),
        ("taiwan province of china", "iso:TW"),
        ("Falkland Islands (Malvinas)", "iso:FK"),
        ("People's Republic of China", "iso:CN"),
        ("Taiwan", "iso:TW"),
    ],
)
def test_a_tables_name_finds_the_country(geo, text, country):
    found = geo.find(text)
    assert [e.place.id for e in found][:1] == [country]
    assert all("Province of China" not in str(e.to_dict()) for e in found)
