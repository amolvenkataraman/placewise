"""Admin 3 units (the share-alike packs' `admin3` layers) are found by name and by kinds="admin3",
on the synthetic world of search_kit."""

import pytest
from search_kit import write_packs

from placewise.engine import Geocoder
from placewise.model import DataSettings, PlaceKind, Settings
from placewise.packs import LayerData, NameData, open_pack, write_pack
from tests.engine.lookup_kit import CREATED, box_feature

ON = Settings(data=DataSettings(share_alike=True))  # the -sa packs are opt-in

BOX = (0.65, -139.7, 0.9, -139.3)  # round Alpha City


@pytest.fixture(scope="module")
def geo(tmp_path_factory):
    out = tmp_path_factory.mktemp("search-admin3")
    layer = LayerData(
        "admin3",
        "polygon",
        {"id": ["osm:r7"], "name": ["Alpha Hills"], "country": ["XA"], "type": ["county"]},
        ("openstreetmap",),
        features=[box_feature(*BOX)],
    )
    names = NameData.from_rows(
        [
            ("Alpha Hills", "admin3", 0, "admin3", 0.45, "official"),
            ("osm:r7", "admin3", 0, "admin3", 0.45, "code"),
        ]
    )
    about = {"share_alike": True, "licence": "ODbL-1.0", "kind": "country", "covers": ["XA"]}
    sa = write_pack(out, "xa-sa", "2026.11", [layer], created=CREATED, names=names, about=about)
    return Geocoder(packs=[*write_packs(out), open_pack(sa)], settings=ON)


def test_an_admin3_unit_is_found_by_its_kind(geo):
    found = geo.find("Alpha Hills", kinds="admin3")
    assert [e.place.id for e in found] == ["osm:r7"]
    assert found[0].place.kind is PlaceKind.ADMIN3 and found[0].place.source == "openstreetmap"
    assert geo.find("Alpha Hills", kinds="admin2") == []


def test_a_lookup_there_answers_admin3_and_names_the_licence(geo):
    r = geo.lookup(0.75, -139.5)
    assert r.admin3.id == "osm:r7" and r.sources["admin3"] == "xa-sa/admin3:polygon"
    assert r.sources["licence"] == "ODbL-1.0"


def test_a_result_names_the_source_of_its_own_row(tmp_path):
    """British districts are the ONS's, in a layer whose first source is OCHA: data 2026.12.1's find()
    credited OCHA with all of them. A `source` the pack doesn't list is no source to name."""
    ids, names = ["o:1", "o:2", "o:3"], ["Hyndburn", "Rossendale", "Pendle"]
    columns = {"id": ids, "name": names, "country": ["XA"] * 3, "source": ["ocha", "ons", "elsewhere"]}
    boxes = [box_feature(k, -139, k + 0.5, -138) for k in range(3)]
    layer = LayerData("admin2", "polygon", columns, ("ocha", "ons"), features=boxes)
    rows = [(n, "admin2", i, "admin2", 0.45, "official") for i, n in enumerate(names)]
    rows += [(i, "admin2", n, "admin2", 0.45, "code") for n, i in enumerate(ids)]
    mixed = write_pack(tmp_path, "mixed", "2026.11", [layer], created=CREATED, names=NameData.from_rows(rows))
    geo = Geocoder(packs=[open_pack(mixed)])
    assert [geo.find(n)[0].place.source for n in names] == ["ocha", "ons", "ocha"]
    assert geo.get("o:2").place.source == "ons"
