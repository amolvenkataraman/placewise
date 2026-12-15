"""Label templates (LabelSettings.template; crates/placewise-engine, results/label.rs) over the
synthetic world of lookup_kit."""

import pytest
from lookup_kit import write_world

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
