"""How packbuild.municipal_borders cleans and compares names."""

from municipal_country_kit import known

from packbuild.municipal_borders.naming import link
from packbuild.municipal_borders.naming.names import Cleaner, bare, unlike
from packbuild.municipal_borders.read import units


def test_a_name_without_its_accents_is_left_out():
    assert bare("Cesme", "Çeşme") and bare("Kadikoy", "Kadıköy")
    assert not any(bare(n, "Çeşme") for n in ("Çeşme", "Chesme"))
    assert not bare("Buca", "Buca") and not bare("BUCA", "Buca")
    spec = {"names": [{"column": "tr", "tag": "tr"}, {"column": "en", "tag": "en"}]}
    row = {"tr": "Selçuk", "en": "Selcuk"}
    unit = units._unit("x:1", spec, row, Cleaner({}), {}, "tr")
    assert (unit.names, unit.bare, unit.published) == ({"tr": "Selçuk"}, ("en",), ("Selcuk",))
    town = known()
    town.english = [f"{n} district" for n in town.name]
    unit.geonames = town.ids[0]
    link.show_own(unit, town, town.index())
    assert unit.town_names and unit.names["en"] == "Selçuk"
    unit = units._unit("x:1", spec, row, Cleaner({}), {}, "tr")
    town.english, unit.geonames = list(town.name), town.ids[0]
    link.show_own(unit, town, town.index())
    assert "en" not in unit.names


def test_unlike_compares_names_of_one_script():
    assert unlike("san borja", ["Miraflores"])
    assert not unlike("Mueang Nakhon Pathom", ["Nakhon Pathom"])
    assert unlike("กรุงเทพ", ["Bangkok"]) is None
    assert unlike("Kemer (lungsod)", ["Kemer"]) and not unlike("Kemer (Antalya)", ["Kemer (Antalya)"])
