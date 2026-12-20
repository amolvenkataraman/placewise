"""The names tables (packbuild.localnames.ship.tables): ranking, curated rows, normalisation, Han
tagging, the split between location and names packs, and the order docs/pack-format.md gives."""

import gzip

from packbuild.localnames.ship import tables
from packbuild.localnames.ship.tables import Builder, Curated, HanScripts
from packbuild.localnames.tags import Local

LIKELY = {
    "ja": "ja-Jpan-JP",
    "fr": "fr-Latn-FR",
    "zh": "zh-Hans-CN",
    "de": "de-Latn-DE",
    "en": "en-Latn-US",
    "he": "he-Hebr-IL",
}
LOCAL = {
    "JP": ["ja"],
    "FR": ["fr"],
    "CN": ["zh-Hans"],
    "HK": ["zh-Hant-HK", "en"],
    "TW": ["zh-Hant-TW"],
    "CA": ["en", "fr"],
    "CA-QC": ["fr"],
    "PS": ["ar"],
}
HAN = HanScripts.from_rules("台↔臺;\n湾↔灣;\n东↔東;\n# comment\n京↔京;\n国↔國;\n区↔區;\n门↔門;\n")


def _builder(curated=None):
    return Builder(LOCAL, LIKELY, curated, HAN)


def _tags(entries, tag):
    return [(t, k, s) for g, t, k, s, _ in entries if g == tag]


def test_ranking_picks_cldr_for_countries_and_wikidata_official_is_an_alias():
    rows = [
        ("fr", "République française", "official", "wikidata"),
        ("fr", "France", "local", "geonames"),
        ("fr", "France", "local", "cldr"),
        ("fr", "Hexagone", "alias", "wikidata"),
    ]
    region, entries = _builder().entries("iso:FR", "country", "FR", "", rows)
    assert region == "FR"
    assert _tags(entries, "fr") == [
        ("France", "local", "cldr"),  # one (tag, text) pair, from its best source
        ("République française", "alias", "wikidata"),
        ("Hexagone", "alias", "wikidata"),
    ]


def test_an_admin1_units_english_name_is_natural_earths_before_wikidatas():
    rows = [
        ("en", "Lima Department", "local", "wikidata"),
        ("en", "Lima", "local", "naturalearth"),
        ("es", "Departamento de Lima", "local", "wikidata"),
        ("es", "Lima", "local", "naturalearth"),
    ]
    _, entries = _builder().entries("ne:PER-591", "admin1", "PE", "", rows)
    # decision 0001 rule 3: CLDR, else Natural Earth's English name; other languages keep the
    # proposed ranking (Wikidata first)
    assert [t for t, *_ in _tags(entries, "en")] == ["Lima", "Lima Department"]
    assert [t for t, *_ in _tags(entries, "es")] == ["Departamento de Lima", "Lima"]


def test_places_rank_national_packs_then_wikidata():
    rows = [
        ("en", "Springfield Town", "local", "geonames"),
        ("en", "Springfield", "local", "wikidata"),
        ("en", "City of Springfield", "official", "pack:usa"),
    ]
    _, entries = _builder().entries("census:1", "locality", "US", "", rows)
    assert _tags(entries, "en")[0] == ("City of Springfield", "official", "pack:usa")


def test_a_name_in_another_script_is_not_the_display_name():
    rows = [
        ("ja", "Tōkyō-to", "local", "wikidata"),
        ("ja", "とうきょうと", "local", "wikidata"),
        ("ja", "東京都", "local", "wikidata"),
    ]
    _, entries = _builder().entries("geonames:1850147", "city", "JP", "", rows)
    assert [t for t, *_ in _tags(entries, "ja")] == ["東京都", "とうきょうと", "Tōkyō-to"]


def test_overrides_come_first_and_the_replaced_name_stays_as_an_alias():
    curated = Curated(
        overrides=[
            {
                "id": "iso:HK",
                "lang": "en",
                "name": "Hong Kong",
                "replaces": "Hong Kong SAR China",
                "decision": "0005",
            }
        ],
        statuses={"0005": "proposed"},
    )
    b = _builder(curated)
    b.pack = "world"
    _, entries = b.entries("iso:HK", "country", "HK", "", [("en", "Hong Kong SAR China", "local", "cldr")])
    assert _tags(entries, "en") == [
        ("Hong Kong", "official", "override"),
        ("Hong Kong SAR China", "alias", "cldr"),
    ]
    assert b.cited == {"world": {"0005": "proposed"}}


def test_a_citys_former_name_is_not_the_one_shown():
    """aliases.json: "Mysore" is Mysuru's former name (Wikidata's English label still), "Sealdah" no
    name of Kolkata. Other languages keep their own ("Mysore" in French)."""
    curated = Curated(aliases=[
        {"text": "Mysore", "kind": "former", "city": "Mysuru", "geonames": 1},
        {"text": "Sealdah", "kind": "suppress", "city": "Kolkata", "geonames": 2},
    ])  # fmt: skip
    rows = [("en", "Mysore", "local", "wikidata"), ("fr", "Mysore", "local", "wikidata"),
            ("en", "Mysuru", "local", "geonames")]  # fmt: skip
    _, entries = _builder(curated).entries("geonames:1", "city", "IN", "", rows)
    assert _tags(entries, "en") == [("Mysuru", "local", "geonames"), ("Mysore", "former", "wikidata")]
    assert _tags(entries, "fr") == [("Mysore", "local", "wikidata")]
    rows = [("en", "Sealdah", "local", "wikidata"), ("en", "Kolkata", "local", "geonames")]
    _, entries = _builder(curated).entries("geonames:2", "city", "IN", "", rows)
    assert _tags(entries, "en") == [("Kolkata", "local", "geonames")]


def test_admin1_names_are_english_overrides_citing_nothing():
    b = _builder(Curated(admin1=[{"id": "iso:MX-DIF", "name": "Mexico City", "ne_name_en": "Mexico"}]))
    _, entries = b.entries("iso:MX-DIF", "admin1", "MX", "MX-DIF", [("en", "Mexico", "local", "pack:world")])
    assert _tags(entries, "en")[0] == ("Mexico City", "official", "override")
    assert dict(b.cited) == {}


def test_excluded_and_replaced_aliases_and_characterising_terms():
    curated = Curated(
        excluded=[
            {"id": "iso:CN", "lang": "en", "name": "Red China", "action": "exclude", "decision": "0054"},
            {
                "id": "iso:CN",
                "lang": "en",
                "name": "Communist China",
                "action": "exclude",
                "decision": "0054",
            },
            {
                "id": "iso:CN",
                "lang": "en",
                "name": "Cathay (old)",
                "action": "replace",
                "replacement": "Cathay",
                "decision": "0054",
            },
        ]
    )
    rows = [
        ("en", "China", "local", "cldr"),
        ("en", "Red China", "alias", "wikidata"),
        ("en", "Communist China", "alias", "wikidata"),
        ("und", "Communist China", "alias", "geonames"),  # dropped whatever its language
        ("en", "Cathay (old)", "alias", "wikidata"),
        ("en", "so-called China", "alias", "geonames"),
    ]
    _, entries = _builder(curated).entries("iso:CN", "country", "CN", "", rows)
    assert [t for t, *_ in _tags(entries, "en")] == ["China", "Cathay"]
    assert not _tags(entries, "und")


def test_cldr_english_country_names_are_normalised():
    b = _builder()
    _, e1 = b.entries("iso:LC", "country", "LC", "", [("en", "St. Lucia", "local", "cldr")])
    _, e2 = b.entries("iso:AG", "country", "AG", "", [("en", "Antigua & Barbuda", "local", "cldr")])
    _, e3 = b.entries("geonames:1", "city", "LC", "", [("en", "St. Lucia", "local", "cldr")])
    assert _tags(e1, "en")[0][0] == "Saint Lucia" and _tags(e2, "en")[0][0] == "Antigua and Barbuda"
    assert _tags(e3, "en")[0][0] == "St. Lucia"  # countries only


def test_han_names_take_the_script_their_characters_show():
    rows = [
        ("zh", "台湾", "local", "cldr"),
        ("zh-Hant", "东京", "alias", "geonames"),
        ("zh", "京", "local", "wikidata"),
        ("zh", "Táiwān", "alias", "wikidata"),
    ]
    _, entries = _builder().entries("iso:TW", "country", "TW", "", rows)
    got = {(t, x) for t, x, *_ in entries}
    assert ("zh-Hans", "台湾") in got and ("zh-Hans", "东京") in got
    assert ("zh-Hant", "京") in got  # the same in both scripts: the region's (TW)
    assert ("zh-Latn", "Táiwān") in got
    assert HAN.script("臺灣") == "Hant" and HAN.script("京") == ""


def test_mul_labels_take_the_local_language_of_their_script():
    rows = [("mul", "Paris", "local", "wikidata"), ("mul", "Парис", "local", "wikidata")]
    _, entries = _builder().entries("geonames:2988507", "city", "FR", "", rows)
    assert [(t, x) for t, x, *_ in entries] == [("fr", "Paris")]


def test_where_each_entry_goes_and_the_region():
    rows = [
        ("fr", "Montréal", "local", "wikidata"),
        ("en", "Montreal", "local", "wikidata"),
        ("de", "Montreal", "local", "wikidata"),
        ("und", "Montreal", "local", "pack:world"),
        ("ja", "モントリオール", "local", "wikidata"),
    ]
    region, entries = _builder().entries("geonames:6077243", "city", "CA", "CA-QC", rows)
    assert region == "CA-QC"
    assert {t: w for t, _, _, _, w in entries} == {
        "de": "names",
        "en": "location",
        "fr": "location",
        "ja": "names",
        "und": "location",
    }
    assert [t for t, *_ in entries] == sorted(t for t, *_ in entries)  # grouped, ascending
    region, _ = _builder().entries("geonames:1", "city", "CA", "CA-ON", rows)
    assert region == "CA"  # no policy entry for Ontario: the country's
    assert _builder().region("", "") == ""


def test_a_country_or_admin1_unit_takes_its_own_region_not_its_points():
    b = _builder()
    # Canada's box centre lies in Nunavut, India's in Odisha: the unit's own code wins
    assert b.region("CA", "CA-NU", "country", "iso:CA") == "CA"
    assert b.region("CA", "CA-ON", "admin1", "iso:CA-QC") == "CA-QC"
    assert b.region("CA", "CA-QC", "admin1", "iso:CA-ON") == "CA"  # no policy entry: the country's


def test_the_table_file_round_trips(tmp_path):
    path = tmp_path / "names.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("\t".join(tables.COLUMNS) + "\n")
        f.write("world\tcities\tgeonames:1\tJP\ten\tTokyo\tlocal\twikidata\tlocation\n")
        f.write("world\tcities\tgeonames:1\tJP\tja\t東京\tlocal\twikidata\tlocation\n")
        f.write("world\tcountries\tiso:JP\tJP\tja\t日本\tlocal\tcldr\tlocation\n")
    got = list(tables.read_table(path))
    assert got[0] == (
        ("world", "cities", "geonames:1"),
        "JP",
        [("en", "Tokyo", "local", "wikidata", "location"), ("ja", "東京", "local", "wikidata", "location")],
    )
    assert got[1][0] == ("world", "countries", "iso:JP")


def test_a_lower_ranked_regional_name_gives_way_to_the_language_keys_winner():
    rows = [
        ("zh-Hant", "台灣", "local", "cldr"),
        ("zh-Hant-TW", "中華民國", "local", "wikidata"),
        ("pt", "Taiwan", "local", "cldr"),
        ("pt-PT", "Taiuã", "local", "cldr"),
    ]
    _, entries = _builder().entries("iso:TW", "country", "TW", "", rows)
    kinds = {(t, x): k for t, x, k, *_ in entries}
    assert kinds[("zh-Hant", "台灣")] == "local"
    assert kinds[("zh-Hant-TW", "中華民國")] == "alias"  # Wikidata ranks below CLDR for countries
    assert kinds[("pt-PT", "Taiuã")] == "local"  # CLDR's own regional name stays


def test_shipped_presence_reads_display_names_against_the_features_own_region(tmp_path):
    from packbuild.localnames import coverage

    path = tmp_path / "names.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("\t".join(tables.COLUMNS) + "\n")
        for row in (
            # Canada: its own region, en and fr local
            ("world", "countries", "iso:CA", "CA", "en", "Canada", "local", "cldr", "location"),
            # a city whose fr name is only an alias: no local display name
            ("world", "cities", "geonames:1", "CA-QC", "en", "Montreal", "local", "wikidata", "location"),
            ("world", "cities", "geonames:1", "CA-QC", "fr", "Montréal", "alias", "geonames", "location"),
            ("world", "cities", "geonames:2", "CA-QC", "fr", "Laval", "local", "wikidata", "location"),
            # an official name of no stated language is the name in both of Canada's (#33), not elsewhere
            ("can", "csd", "statcan:3", "CA-QC", "und", "Saguenay", "official", "pack:can", "location"),
            ("can", "csd", "statcan:4", "CA-QC", "und", "Chicoutimi", "alias", "pack:can", "location"),
            ("world", "cities", "geonames:5", "JP", "und", "Nagoya", "local", "pack:world", "location"),
        ):
            f.write("\t".join(row) + "\n")
    got = coverage.shipped_presence(path, Local(LOCAL, {}))
    assert got["world/countries/iso:CA"] == (True, False, True)
    assert got["world/cities/geonames:1"] == (False, False, True)
    assert got["world/cities/geonames:2"] == (True, True, False)
    assert got["can/csd/statcan:3"] == (True, True, True)
    assert got["can/csd/statcan:4"] == got["world/cities/geonames:5"] == (False, False, False)


def test_hong_kong_takes_cldrs_short_form_in_every_language():
    rows = [
        ("zh-Hant", "中國香港特別行政區", "local", "cldr"),
        ("zh-Hant", "香港", "alias", "cldr"),
        ("zh", "香港", "alias", "cldr"),  # the same text from CLDR's bare zh, tagged zh-Hant in HK
        ("zh", "中国香港特别行政区", "local", "cldr"),  # CLDR zh's default, tagged zh-Hans by script
        ("zh-Hans", "香港", "local", "wikidata"),
        ("fr", "R.A.S. chinoise de Hong Kong", "local", "cldr"),
        ("fr", "Hong Kong", "alias", "cldr"),
    ]
    b = _builder()
    _, entries = b.entries("iso:HK", "country", "HK", "", rows)
    kinds = {(t, x): k for t, x, k, *_ in entries}
    assert kinds[("zh-Hant", "香港")] == "local" and kinds[("zh-Hant", "中國香港特別行政區")] == "alias"
    assert kinds[("fr", "Hong Kong")] == "local"
    # zh-Hans has the short form from CLDR too, so CLDR's ranking puts it first
    assert kinds[("zh-Hans", "中国香港特别行政区")] == "alias"
    hans = [(x, k, src) for t, x, k, src, *_ in entries if t == "zh-Hans"]
    assert hans[0] == ("香港", "local", "cldr")
    assert entries[0][1] in ("Hong Kong", "香港")  # display names first in their tag


def test_macao_takes_cldrs_short_form_in_each_script():
    rows = [
        ("zh-Hant", "中國澳門特別行政區", "local", "cldr"),
        ("zh-Hant", "澳門", "alias", "cldr"),
        ("zh", "中国澳门特别行政区", "local", "cldr"),
        ("zh", "澳门", "alias", "cldr"),
    ]
    _, entries = _builder().entries("iso:MO", "country", "MO", "", rows)
    kinds = {(t, x): k for t, x, k, *_ in entries}
    assert kinds[("zh-Hant", "澳門")] == "local" and kinds[("zh-Hant", "中國澳門特別行政區")] == "alias"
    assert kinds[("zh-Hans", "澳门")] == "local" and kinds[("zh-Hans", "中国澳门特别行政区")] == "alias"


def test_names_coverage_takes_what_coverage_passes_to_names_of():
    import inspect

    from packbuild.coverage.compute import Coverage
    from packbuild.localnames.coverage import NamesCoverage

    params = inspect.signature(NamesCoverage.names_of).parameters
    assert list(params) == list(inspect.signature(Coverage.names_of).parameters)
