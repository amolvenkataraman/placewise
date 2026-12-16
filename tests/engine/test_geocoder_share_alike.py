"""Share-alike (`-sa`, ODbL) packs are opt-in (data.share_alike; docs/share-alike.md): a Geocoder
refuses one it is handed without the setting, and opens the installed ones only with it."""

import pytest
from lookup_kit import box_feature
from worldview_kit import write_world

from placewise.constants import naming as naming_const
from placewise.engine import Geocoder
from placewise.engine._ondemand import installed_packs
from placewise.model import DataSettings, Settings
from placewise.packs import LayerData, write_pack

ON = Settings(data=DataSettings(share_alike=True))


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    out = tmp_path_factory.mktemp("sa")
    world = write_world(out)
    columns = {"id": ["osm:r1"], "name": ["Alpha Okrug"], "country": ["XA"], "type": [""]}
    layer = LayerData(naming_const.ADMIN2_LAYER, "polygon", columns, ("openstreetmap",),
                      features=[box_feature(10, -150, 11, -149, fid="osm:r1")])  # fmt: skip
    sa = write_pack(out, "xa-sa", "2026.12", [layer], created="2026-12-16T00:00:00Z",
                    about={"kind": "country", "covers": ["XA"], "share_alike": True})  # fmt: skip
    return world, sa


def test_a_share_alike_pack_is_refused_without_the_opt_in(packs):
    with pytest.raises(ValueError, match=r"data\.share_alike = true"):
        Geocoder(packs=list(packs))
    Geocoder(packs=packs[:1])  # the rest open as before


def test_with_the_opt_in_it_answers(packs):
    r = Geocoder(packs=list(packs), settings=ON).lookup(10.5, -149.5)
    assert r.admin2.id == "osm:r1" and r.sources["admin2"] == "xa-sa/admin2:polygon"


class _Store:
    def __init__(self, names):
        self.names = names

    def installed(self):
        return {n: ["2026.12"] for n in self.names}

    def current(self, name):
        return f"/packs/{name}-2026.12"


def test_installed_share_alike_packs_open_only_with_the_opt_in():
    store = _Store(["world", "usa", "rus-sa", "world-sa"])
    assert installed_packs(store) == ["/packs/usa-2026.12"]
    assert installed_packs(store, share_alike=True) == [
        "/packs/usa-2026.12",
        "/packs/rus-sa-2026.12",
        "/packs/world-sa-2026.12",
    ]
