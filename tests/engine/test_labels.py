"""Label templates (LabelSettings.template; crates/placewise-engine, results/label.rs) over the
synthetic world of lookup_kit."""

import pytest
from lookup_kit import CREATED, box_feature, write_world

from placewise.engine import Geocoder
from placewise.model import LabelSettings, Settings


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("labels"))


def test_label_template(world):
    settings = Settings(label=LabelSettings(template="{city} ({country})"))
    comma = Geocoder(packs=[world], settings=Settings(label=LabelSettings(template="{city}, {country}")))
    geo = Geocoder(packs=[world], settings=settings)
    assert geo.lookup(0.75, -139.45).label == "Alpha City (Alphaland)"
    assert comma.lookup(0.05, -138.55).label == "Betaland"  # empty parts and their separators drop


def test_label_template_braces_and_unknown_names(world):
    settings = Settings(label=LabelSettings(template="{{{city}}} {nowhere}"))
    assert Geocoder(packs=[world], settings=settings).lookup(0.75, -139.45).label == "{Alpha City}"


@pytest.mark.parametrize(
    "template", ["{city!r}", "{city:>20}", "{city.upper}", "{city[0]}", "{}", "{0}", "{city", "a}"]
)
def test_label_template_takes_only_field_names(template):
    with pytest.raises(ValueError, match=r"label\.template"):
        LabelSettings(template=template)


def test_an_admin1_under_the_countrys_stored_name_stays_beside_its_iso_name(tmp_path):
    """Natural Earth stores "Macau" for the country and its admin 1; the country is shown as "Macao"
    (decision 0006), so the admin 1 is no repeat of it."""
    from placewise.packs import LayerData, write_pack

    def layer(name, columns):
        box = [box_feature(0, -140, 1, -139, fid=columns["id"][0])]
        types = dict.fromkeys(columns, "str")
        return LayerData(name, "polygon", columns, ("synthetic",), features=box, types=types)

    codes = {"iso2": ["MO"], "iso3": ["MAC"], "adm0_a3": ["MAC"], "sovereign": ["China"]}
    countries = layer("countries", {"id": ["iso:MO"], "name": ["Macau"], **codes})
    admin1 = layer("admin1", {"id": ["iso:MO-M"], "name": ["Macau"], "iso": ["MO-M"], "country": ["MO"]})
    geo = Geocoder(packs=[write_pack(tmp_path, "world", "2026.11", [countries, admin1], created=CREATED)])
    assert geo.lookup(0.5, -139.5).label == "Macau, Macao"
