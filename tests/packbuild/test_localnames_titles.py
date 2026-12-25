"""packbuild.localnames.ship.titles: a place by its name, not by the title a source files it under."""

import pytest

from packbuild import repack
from packbuild.localnames.ship.titles import bare, plain
from packbuild.quality_names import described


def _cands(own, *rows):
    return [["und", own, "local", "pack:world", False], *([*r, "wikidata", False] for r in rows)]


def _shown(cands, tag):
    return [c[1] for c in cands if c[0] == tag and c[2] in ("official", "local")]


@pytest.mark.parametrize(
    ("text", "own", "name"),
    [
        ("Bağcılar (şehir)", "Bağcılar", "Bağcılar"),
        ("કોઠારીયા(સંભલપુર)તા.રાજકોટ", "Kotharia", "કોઠારીયા"),
        ("Duminichi (settlement), Kaluga Oblast", "Duminichi", "Duminichi"),
        ("Bösingen (Freiburg, Germany)", "Bösingen", "Bösingen"),
        ("Cuenca, Ecuador", "Cuenca", "Cuenca"),
        ("बाड़ी, रायसेन", "Badi", "बाड़ी"),
        ("Municipio de Huaniqueo", "Huaniqueo de Morales", "Huaniqueo"),
        ("Općina Ston", "Ston", "Ston"),
        ("municipality seat of Schönaich, Baden-Württemberg, Germany", "Schönaich", "Schönaich"),
        ("Gemeindeverwaltung von Schönaich", "Schönaich", "Schönaich"),
        ("Washington, D.C.", "Washington", "Washington, D.C."),
        ("Guayabal (Armero)", "Guayabal (Armero)", "Guayabal (Armero)"),
        (
            "Islamorada, Village of Islands",
            "Islamorada, Village of Islands",
            "Islamorada, Village of Islands",
        ),
        ("Ciudad de México", "Mexico City", "Ciudad de México"),
        ("[ˈmɛdʑu.ɡɔːrjɛ]", "Međugorje", "[ˈmɛdʑu.ɡɔːrjɛ]"),
    ],
)
def test_the_bare_name(text, own, name):
    assert bare(text, own) == name


def test_a_body_is_dropped_only_from_a_name_the_place_has():
    assert bare("Ciudad de Sevilla", "Seville", {"sevilla"}) == "Sevilla"
    assert bare("Temamatla Municipality", "Temamatla", {"temamatla"}) == "Temamatla"
    assert bare("City of London", "London", {"londinium"}) == "City of London"


def test_the_title_stays_searchable_and_the_name_is_shown():
    out = plain("city", _cands("Zumpango", ("es", "Municipio de Zumpango", "local")))
    assert _shown(out, "es") == ["Zumpango"]
    assert ["es", "Municipio de Zumpango", "alias", "wikidata", False] in out


def test_a_description_or_another_places_name_is_not_shown():
    rows = [("en", "Tehsil in Rajasthan, India", "local"), ("en", "Siwana", "local")]
    assert _shown(plain("city", _cands("Siwāna", *rows)), "en") == ["Siwana"]
    rows = [("eu", "Elexalde (Ibarrangelu)", "local"), ("eu", "Ibarrangelu", "local")]
    assert _shown(plain("city", _cands("Ibarrangelu", *rows)), "eu") == ["Ibarrangelu"]
    assert _shown(plain("city", _cands("Međugorje", ("bs", "[ˈmɛdʑu.ɡɔːrjɛ]", "local"))), "bs") == []
    assert _shown(plain("city", _cands("Útica", ("es", "v", "local"))), "es") == []


def test_only_places_are_renamed():
    rows = [("en", "Congo (Kinshasa)", "local")]
    assert plain("country", _cands("Congo", *rows)) == _cands("Congo", *rows)


def test_a_published_tables_entries_keep_their_order_around_the_new_name():
    entries = [
        ("es", "Pomer (localidad)", "local", "wikidata"),
        ("es", "Pomer", "local", "geonames"),
        ("es", "Pomar", "alias", "wikidata"),
        ("und", "Pomer", "local", "pack:world"),
    ]
    assert repack.retitled("city", entries) == [
        ("es", "Pomer", "local", "wikidata"),
        ("es", "Pomer (localidad)", "alias", "wikidata"),
        ("es", "Pomar", "alias", "wikidata"),
        ("und", "Pomer", "local", "pack:world"),
    ]
    assert repack.retitled("city", entries[1:]) is not None
    assert repack.retitled("", entries) is entries


def test_the_check_and_the_build_agree():
    for shown, name in (("Lima (Buenos Aires)", "Lima"), ("Municipio de Zumpango", "Zumpango")):
        assert described(shown, name)
        assert not described(bare(shown, name), name)
