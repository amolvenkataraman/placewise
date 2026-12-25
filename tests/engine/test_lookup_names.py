"""Names in local languages (#14) on the synthetic world of lookup_kit, converted to schema 3 with
a names table on its cities: Place.name, name_en and names, the names settings, languages=, and
labels. Alphaland's policy is French, Betaland's German."""

import json

import numpy as np
import pytest
from lookup_kit import write_world

from packbuild.pack3.convert import Converter, Source, section_list
from placewise import Name, Place, _core
from placewise.engine import Geocoder
from placewise.model import NameSettings, Settings

TAGS = ["de", "en", "fr"]
KINDS = ["official", "local", "alias", "transliteration", "former", "abbreviation"]
SOURCES = ["cldr", "wikidata"]
REGIONS = ["", "XA", "XB"]
NAMES = {  # city id -> (region, [(tag, text, kind, source)]), tags ascending
    "geonames:1": (
        "XA",
        [("en", "Alpha City", "official", "cldr"), ("fr", "Ville Alpha", "official", "cldr")],
    ),
    "geonames:3": (
        "XB",
        [("de", "Betastadt", "official", "wikidata"), ("en", "Beta Town", "official", "cldr")],
    ),
    "geonames:4": ("XA", [("fr", "Sudby", "alias", "wikidata")]),  # an alias is never a display name
}
ALPHA_CITY, BETA_TOWN, SOUTHBY, TINYVILLE = (0.75, -139.5), (0.25, -138.97), (0.2, -139.2), (0.75, -139.35)


def _names_sections(ids):
    tag, text, kind, source, start, region = [], [], [], [], [0], []
    strings, at = bytearray(b"\0"), {}
    for fid in ids:
        where, entries = NAMES.get(fid, ("", []))
        for t, s, k, src in entries:
            if s not in at:
                at[s] = len(strings)
                strings += s.encode() + b"\0"
            tag.append(TAGS.index(t))
            text.append(at[s])
            kind.append(KINDS.index(k))
            source.append(SOURCES.index(src))
        start.append(len(tag))
        region.append(REGIONS.index(where))
    p = "cities/names/"
    return {
        p + "tag": np.array(tag, "<u2"),
        p + "text": np.array(text, "<u4"),
        p + "kind": np.array(kind, "u1"),
        p + "source": np.array(source, "u1"),
        p + "start": np.array(start, "<u4"),
        p + "region": np.array(region, "<u2"),
        p + "strings": bytes(strings),
    }, tag


@pytest.fixture(scope="module")
def pw(tmp_path_factory):
    root = tmp_path_factory.mktemp("names")
    src = Source(write_world(root / "s2"))
    conv = Converter(src)
    manifest, sections = conv.convert()
    ids = [str(i) for i in np.asarray(src.ids("cities"), dtype=object)[conv.perm["cities"][0]]]
    extra, tags = _names_sections(ids)
    sections.update(extra)
    manifest["names"] = {
        "format": 1, "tags": TAGS, "kinds": KINDS, "sources": SOURCES, "regions": REGIONS,
        "policy": {"XA": ["fr"], "XB": ["de"]}, "layers": {"cities": {"entries": len(tags)}},
    }  # fmt: skip
    manifest["languages"] = {TAGS[t]: tags.count(t) for t in sorted(set(tags))}
    out = root / "world-2026.11.pw"
    _core.write_pw(json.dumps(manifest), section_list(sections), str(out), compress=False)
    return out


def _geo(pw, **names):
    return Geocoder(packs=[pw], settings=Settings(names=NameSettings(**names)))


def test_place_has_local_and_english_names(pw):
    city = _geo(pw).lookup(*ALPHA_CITY).city
    assert (city.name, city.name_en) == ("Ville Alpha", "Alpha City")
    assert city.names == (
        Name("Alpha City", "en", "official", "cldr"),
        Name("Ville Alpha", "fr", "official", "cldr"),
    )
    town = _geo(pw).lookup(*BETA_TOWN).city
    assert (town.name, town.name_en) == ("Betastadt", "Beta Town")


def test_languages_choose_the_name(pw):
    geo = _geo(pw)
    assert geo.lookup(*ALPHA_CITY, languages=["en"]).city.name == "Alpha City"
    assert geo.lookup(*BETA_TOWN, languages="fr,local").city.name == "Betastadt"  # no French: local
    assert geo.lookup(*ALPHA_CITY).city.name == "Ville Alpha"  # cached per languages, not shared
    [a, b] = geo.lookup_many([ALPHA_CITY[0], BETA_TOWN[0]], [ALPHA_CITY[1], BETA_TOWN[1]], languages=["de"])
    assert (a.city.name, b.city.name) == ("Ville Alpha", "Betastadt")  # no German for Alpha City: local
    with pytest.raises(ValueError):
        geo.lookup(*ALPHA_CITY, languages=["not a tag!"])


def test_settings_and_regions(pw):
    assert _geo(pw, languages=("en",)).lookup(*ALPHA_CITY).city.name == "Alpha City"
    assert _geo(pw, regions={"XA": ["en"]}).lookup(*ALPHA_CITY).city.name == "Alpha City"
    assert _geo(pw, regions={"xa": ["local"]}).lookup(*ALPHA_CITY).city.name == "Ville Alpha"
    assert NameSettings().languages == ("local",)
    assert NameSettings(languages=["EN_gb", "local"]).languages == ("en-GB", "local")
    with pytest.raises(ValueError):
        NameSettings(regions={"Narnia": ["en"]})


def test_rows_without_display_names_keep_their_own(pw):
    geo = _geo(pw)
    south = geo.lookup(*SOUTHBY).city
    assert (south.name, south.name_en) == ("Southby", None)
    assert south.names == (Name("Sudby", "fr", "alias", "wikidata"),)
    tiny = geo.lookup(*TINYVILLE).city
    assert (tiny.name, tiny.name_en, tiny.names) == ("Tinyville", None, ())
    assert "names" not in tiny.to_dict() and "name_en" not in tiny.to_dict()


def test_labels_use_the_resolved_name(pw):
    geo = _geo(pw)
    assert geo.lookup(*ALPHA_CITY).label.startswith("Ville Alpha")
    assert geo.lookup(*ALPHA_CITY, languages=["en"]).label.startswith("Alpha City")


def test_places_round_trip():
    place = Place(
        "geonames:1", "Ville Alpha", "locality", name_en="Alpha City",
        names=[Name("Ville Alpha", "fr", "official", "cldr")],
    )  # fmt: skip
    doc = place.to_dict()
    assert doc["names"] == [{"text": "Ville Alpha", "tag": "fr", "kind": "official", "source": "cldr"}]
    assert Place.from_dict(doc) == place
    with pytest.raises(ValueError):
        Name("x", "en", "nickname")


def test_names_settings_from_env_and_toml(tmp_path):
    from placewise.config import load_settings
    from placewise.config.write import set_setting

    env = {"PLACEWISE_NAMES_LANGUAGES": "local,en", "PLACEWISE_NAMES_REGIONS": "in-tn=ta,en; IN-KA=kn"}
    names = load_settings(path=False, env=env).names
    assert names.languages == ("local", "en")
    assert names.regions == {"IN-TN": ("ta", "en"), "IN-KA": ("kn",)}
    path = tmp_path / "placewise.toml"
    set_setting(path, "names", "regions", {"IN-TN": ["ta", "en"]})
    assert load_settings(path=path, env={}).names.regions == {"IN-TN": ("ta", "en")}


def test_server_languages_parameter():
    from placewise.service.server import validation

    assert validation.languages(None) is None
    assert validation.languages("local, EN") == ("local", "en")
    assert validation.languages(["zh_hant_hk"]) == ("zh-Hant-HK",)
    for bad in ("x!", 3, ["en"] * 17):
        with pytest.raises(validation.ApiError):
            validation.languages(bad)


def test_a_units_official_names_come_before_the_world_packs(pw, tmp_path):
    from municipal_kit import UNITS, layer, write

    from packbuild import municipal

    def geo(where, **given):
        units = layer("admin2", UNITS[:2])
        units.columns.update(name_fr=["Commune Alpha", ""], name_de=["Alphastadt", "Kleinstadt"])
        links = {"xaa:1": "geonames:1", "xaa:2": "geonames:2"}
        pack = write(where, "xaa", [municipal.official(units, geonames=links, **given)])
        return Geocoder(packs=[pw, pack])

    # linked, but the names are the district's: the world pack's stand
    assert geo(tmp_path / "a").lookup(*ALPHA_CITY).city.name == "Ville Alpha"
    g = geo(tmp_path / "b", town_names={"xaa:1", "xaa:2"})
    city = g.lookup(*ALPHA_CITY).city
    assert (city.id, city.name, city.name_en) == ("geonames:1", "Commune Alpha", "Alpha City")
    assert city.names[:3] == (
        Name("Commune Alpha", "fr", "official"),
        Name("Alphastadt", "de", "official"),
        Name("Alpha City", "en", "official", "cldr"),
    )
    assert Name("Ville Alpha", "fr", "official", "cldr") in city.names[3:]  # still known, not shown
    assert g.lookup(*ALPHA_CITY, languages=["de"]).city.name == "Alphastadt"
    some = geo(tmp_path / "c", town_names={"xaa:1": ("de",)}).lookup(*ALPHA_CITY).city
    assert some.name == "Ville Alpha" and some.names[0].text == "Alphastadt"  # only the German one
    assert g.lookup(*ALPHA_CITY, languages=["en"]).city.name == "Alpha City"
    assert "Commune Alpha" in [n.place.name for n in g.lookup(*TINYVILLE).near]  # the same everywhere
    # a town without a name in the language shown keeps the stored one
    assert g.lookup(*TINYVILLE).city.name == "Tinyville"
    assert g.lookup(*BETA_TOWN).city.name == "Betastadt"
