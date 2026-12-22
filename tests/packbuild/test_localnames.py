"""The names prototype (packbuild.localnames): tags, scripts, readers, joins and analysis, on
small made-up inputs; nothing here touches the network or the archive."""

import gzip
import struct
import types

import pytest

from packbuild.localnames import analysis, candidates, checks, tags
from packbuild.localnames.sources import wikidata
from packbuild.localnames.sources.readers import dbf_records
from packbuild.localnames.tags import Local

CANON = tags.Canon(
    aliases={"fra": "fr", "zho": "zh", "iw": "he", "sh": "sr-Latn"},
    likely={"zh-TW": "zh-Hant-TW", "zh-CN": "zh-Hans-CN", "zh": "zh-Hans-CN", "sr": "sr-Cyrl-RS",
            "ja": "ja-Jpan-JP", "en": "en-Latn-US", "fr": "fr-Latn-FR"},
)  # fmt: skip


@pytest.mark.parametrize(
    "code, tag",
    [
        ("fra", "fr"), ("iw", "he"), ("sh", "sr-Latn"), ("zh-TW", "zh-Hant-TW"), ("zh_Hant_HK", "zh-Hant-HK"),
        ("zh-hant", "zh-Hant"), ("sr-ec", "sr-Cyrl"), ("sr-el", "sr-Latn"), ("zh-min-nan", "nan"),
        ("en-gb", "en-GB"), ("pt-BR", "pt-BR"), ("be-tarask", "be-tarask"), ("mul", "mul"), ("", "und"),
        ("nan-latn-pehoeji", "nan-Latn-pehoeji"),
    ],
)  # fmt: skip
def test_codes_become_canonical_bcp47(code, tag):
    assert CANON(code) == tag


@pytest.mark.parametrize("code", ["simple", "wkdt", "1234"])
def test_codes_that_name_no_language_are_dropped(code):
    assert CANON(code) is None


@pytest.mark.parametrize(
    "text, script",
    [("Paris", "Latn"), ("Москва", "Cyrl"), ("北京", "Hani"), ("東京都", "Hani"), ("さいたま市", "Jpan"),
     ("서울", "Hang"), ("서울特別市", "Kore"), ("القاهرة", "Arab"), ("123", ""), ("Paris Москва", ""),
     ("\U00031350市", "Hani"), ("\U000323af", "Hani"), ("\U000323b0", "Hani")],
)  # fmt: skip
def test_detect_script(text, script):
    assert tags.detect_script(text) == script


def test_match_key_ignores_case_space_punctuation_and_variant_characters():
    assert candidates.match_key("Saint-Denis") == candidates.match_key("saint denis")
    assert candidates.match_key("台北市") == candidates.match_key("臺北市")
    assert candidates.match_key("Ｔｏｋｙｏ") == candidates.match_key("tokyo")


def _dbf(fields, rows):
    header_len = 32 + 32 * len(fields) + 1
    size = 1 + sum(n for _, n in fields)
    out = bytearray(struct.pack("<BBBBIHH20x", 3, 126, 1, 1, len(rows), header_len, size))
    for name, n in fields:
        out += name.encode().ljust(11, b"\0") + b"C" + b"\0" * 4 + bytes([n]) + b"\0" * 15
    out += b"\r"
    for deleted, values in rows:
        out += b"*" if deleted else b" "
        for (_, n), v in zip(fields, values, strict=True):
            out += v.encode().ljust(n, b" ")
    return bytes(out)


def test_dbf_records_reads_strings_skips_deleted_and_tolerates_overflow():
    data = _dbf(
        [("NAME", 8), ("POP", 6)], [(False, ["Lyon", "**"]), (True, ["Gone", "1"]), (False, ["Nice", "34"])]
    )
    assert list(dbf_records(data)) == [{"NAME": "Lyon", "POP": "**"}, {"NAME": "Nice", "POP": "34"}]


def test_wikidata_literals_and_batches():
    assert wikidata.parse_literal('"巴黎"@zh-hant') == ("巴黎", "zh-hant")
    assert wikidata.parse_literal('"say \\"hi\\""@en') == ('say "hi"', "en")
    assert wikidata.parse_literal("<http://x>") == (None, None)
    qs = wikidata.queries(wikidata.LABELS, ["Q1", "Q2", "Q3"], batch=2)
    assert len(qs) == 2 and "wd:Q1 wd:Q2" in qs[0] and "wd:Q3" in qs[1]
    codes = wikidata.queries(wikidata.CODES, ["P882 01001", "P6425 12", "P882 01003"], batch=5)
    assert len(codes) == 2 and '"01001" "01003"' in codes[1] and "wdt:P882" in codes[1]


def test_wikidata_pages_are_read_back(tmp_path):
    (tmp_path / "page-0000.tsv").write_text(
        '?q\t?kind\t?name\n"Q90"\t"label"\t"Paris"@fr\n', encoding="utf-8"
    )
    (tmp_path / "page-0001.tsv").write_text(
        '?q\t?kind\t?name\n"Q90"\t"alias"\t"Lutèce"@fr\n', encoding="utf-8"
    )
    assert list(wikidata.read_labels(tmp_path)) == [
        ("Q90", "label", "fr", "Paris"),
        ("Q90", "alias", "fr", "Lutèce"),
    ]


@pytest.mark.parametrize(
    "a, b, cls",
    [("Saint-Denis", "Saint Denis", "case_space_punct"), ("Sao Paulo", "São Paulo", "diacritics"),
     ("Tokyo", "Tokyo Metropolis", "qualifier"), ("札幌", "札幌市", "qualifier"),
     ("广州", "廣州", "han_variant"), ("Moskva", "Москва", "script"), ("Bombay", "Mumbai", "different")],
)  # fmt: skip
def test_conflict_classes(a, b, cls):
    assert analysis.classify(a, b) == cls


def test_ranking_prefers_cldr_for_countries_and_national_gazetteers_for_places():
    admin = {"cldr": ("Japon", "local"), "wikidata": ("Japon", "local"), "geonames": ("Le Japon", "local")}
    assert analysis.winner("country", admin) == ("cldr", "Japon")
    place = {
        "wikidata": ("札幌", "local"),
        "mlit-ksj-n03": ("札幌市", "official"),
        "geonames": ("札幌市", "local"),
    }
    assert analysis.winner("city", place) == ("mlit-ksj-n03", "札幌市")
    # a formal name (Wikidata's P1448) never beats a label
    formal = {"wikidata": ("中华人民共和国", "official")}
    assert analysis.winner("country", {**formal, "geonames": ("中国", "local")}) == ("geonames", "中国")


def test_local_language_matching_checks_the_script():
    local = Local(
        {"TW": ["zh-Hant"], "RS": ["sr", "sr-Latn"], "IN": ["hi", "en"], "FR": ["fr"]}, CANON.likely
    )
    assert local.matches("TW", "zh-Hant-TW", "臺北") == (True, True)
    assert local.matches("TW", "zh", "台北") == (True, True)  # Han: cannot tell the variant
    assert local.matches("TW", "zh-Hans", "台北") == (False, False)
    assert local.matches("RS", "sr-Latn", "Beograd") == (True, True)
    assert local.matches("IN", "en", "Delhi") == (True, False)
    assert local.matches("FR", "mul", "Lyon") == (True, True)
    assert local.matches("FR", "de", "Lyon") == (False, False)


def test_candidate_table_round_trip(tmp_path):
    class Feats:
        fid, group, country = ["world/cities/geonames:1"], ["city"], ["FR"]

    t = candidates.Table(Feats)
    t.add(0, "fr", " Paris​ ", "local", "geonames", "gn")
    t.add(0, "fr", "Paris", "local", "geonames", "gn")  # duplicate after cleaning
    t.add(0, "en", "", "local", "geonames", "gn")  # empty
    t.add(0, None, "X", "local", "geonames", "gn")  # no language
    path = tmp_path / "c.tsv.gz"
    t.write(path)
    rows = list(candidates.read(path))
    want = {"fid": "world/cities/geonames:1", "group": "city", "country": "FR", "tag": "fr", "name": "Paris"}
    assert rows == [{**want, "kind": "local", "source": "geonames", "method": "gn"}]
    with gzip.open(path, "rt") as f:
        assert f.readline().startswith("fid\tgroup")


def test_presence_counts_only_official_and_local_names():
    local = Local({"JP": ["ja"]}, CANON.likely)

    data = types.SimpleNamespace(
        by_feature={
            "a": [("ja-Latn", "Tokyo", "transliteration", "s", "m"), ("en", "Tokyo", "alias", "s", "m")],
            "b": [("ja", "東京", "local", "s", "m"), ("en", "Tokyo", "local", "s", "m")],
        },
        country={"a": "JP", "b": "JP"},
    )
    assert analysis.presence(data, local) == {"a": (False, False, False), "b": (True, True, True)}


def test_characterising_terms_are_found():
    assert analysis.CHARACTERISING.search("Israeli-occupied territories")
    assert analysis.CHARACTERISING.search("Red China")
    assert not analysis.CHARACTERISING.search("Taiwan")


def test_a_regions_languages_take_precedence_over_its_countrys():
    local = Local({"CN": ["zh-Hans"], "CN-XZ": ["bo", "zh-Hans"]}, CANON.likely)
    assert local.matches("CN", "bo", "ལྷ་ས", "CN-XZ") == (True, True)
    assert local.matches("CN", "bo", "ལྷ་ས", "CN-GD") == (False, False)
    assert local.matches("CN", "zh-Hans", "拉萨", "CN-XZ") == (True, True)


def test_language_policy_files(tmp_path):
    import json

    from packbuild.localnames import pipeline

    (tmp_path / "world.json").write_text(json.dumps({"countries": {"CN": {"languages": ["zh-Hans"]}}}))
    (tmp_path / "chn.json").write_text(
        json.dumps({"subdivisions": {"iso:CN-XZ": {"languages": ["bo", "zh-Hans"]}}})
    )
    local, basis = pipeline.language_policy(tmp_path)
    assert local == {"CN": ["zh-Hans"], "CN-XZ": ["bo", "zh-Hans"]}
    assert set(basis.values()) == {"datasets/languages"}


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("Tokoza", "Thokoza", True),  # spelling
        ("Gheddiya", "Ghediya", True),
        ("Santa, Peru", "Santa", True),  # a word in common
        ("Ore (kapital sa distrito)", "Ore", True),
        ("Au (Breisgau)", "Au", True),
        ("松原市", "松原", True),  # one inside the other
        ("Bisingen", "Balingen", False),  # a neighbouring town
        ("Nizhnekamsk", "Blagoveshchensk", False),
        ("Board of Investments", "Japitan", False),
    ],
)
def test_names_resemble_by_spelling_words_or_containment(a, b, same):
    key = checks.resemble_key
    assert checks.resembles({key(a)}, {key(b)}) is same


def test_wikidata_names_of_another_item_are_dropped():
    Feats = types.SimpleNamespace(  # noqa: N806
        fid=["world/cities/geonames:1", "world/cities/geonames:2", "world-notable/notable/wikidata:Q3"],
        group=["city"] * 3,
        country=["PH", "RU", "IT"],
        layer=["world/cities", "world/cities", "world-notable/notable"],
        stored=[[("und", "Japitan", "local")], [("und", "Blagoveshchensk", "local")], []],
    )

    t = candidates.Table(Feats)
    t.add(0, "und", "Japitan", "local", "pack:world", "stored")
    t.add(0, "en", "Board of Investments", "local", "wikidata", "qid<-gn")  # GeoNames' link: an agency
    t.add(1, "und", "Blagoveshchensk", "local", "pack:world", "stored")
    t.add(1, "ru", "Благовещенск", "local", "geonames", "gn")
    t.add(1, "en", "Blagoveshchensk", "local", "wikidata", "qid<-P1566")  # the right item
    t.add(1, "ru", "Благовещенск", "local", "wikidata", "qid<-P1566")
    t.add(2, "en", "Saint Victor", "local", "pack:world-notable", "stored")
    t.add(2, "en", "St. Viktor Collegiate Church", "local", "wikidata", "qid")  # the feature's own item
    lnk = types.SimpleNamespace(qid={Feats.fid[0]: ("Q1", "qid<-gn"), Feats.fid[1]: ("Q2", "qid<-P1566")})
    joiner = types.SimpleNamespace(T=t, feats=Feats, lnk=lnk)
    assert checks.other_items(joiner) == 1
    left = {(t.row[i], t.name[i], t.source[i]) for i in range(len(t))}
    assert (0, "Board of Investments", "wikidata") not in left
    assert (0, "Japitan", "pack:world") in left
    assert (1, "Blagoveshchensk", "wikidata") in left
    assert (2, "St. Viktor Collegiate Church", "wikidata") in left
    t.add(0, "en", "Board of Investments", "local", "wikidata", "qid<-gn")  # dropped, so new again
    assert len(t) == len(left) + 1


def test_a_pseudo_unit_takes_natural_earths_names_not_its_sovereigns(tmp_path):
    import zipfile

    fields = [("ISO_A2_EH", 2), ("ADM0_A3", 3), ("NAME_EN", 30), ("NAME_FR", 30)]
    rows = [
        (False, ["FR", "FRA", "France", "France"]),
        (False, ["FR", "CLP", "Clipperton Island", "Île de Clipperton"]),
    ]
    path = tmp_path / "countries.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ne_10m_admin_0_countries.dbf", _dbf(fields, rows))
    empty = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("x.dbf", _dbf([("X", 1)], []))

    Feats = types.SimpleNamespace(  # noqa: N806
        fid=["world/countries/iso:FR", "world/countries/ne:CLP"], group=["country"] * 2, country=["FR", "FR"]
    )

    j = types.SimpleNamespace(
        T=candidates.Table(Feats), feats=Feats, by_iso2={"FR": [0]}, adm0={0: "FRA"},
        by_sub={}, by_gn={}, by_qid={}, canon=lambda t: t, guess_tag=lambda c, n: None,
        _near_index=lambda groups: {}, _nearest_named=lambda *a: None,
    )  # fmt: skip
    j._ne_names = lambda rows, row, source, method, local=None: candidates.Joiner._ne_names(
        j, rows, row, source, method, local
    )
    candidates.Joiner.naturalearth(j, path, empty, empty)
    names = {(j.T.row[i], j.T.name[i]) for i in range(len(j.T))}
    assert (0, "France") in names
    assert (0, "Clipperton Island") not in names and (0, "Île de Clipperton") not in names


def test_countries_are_keyed_by_their_own_code():
    from packbuild.localnames import features

    keys = dict((k, (f, p)) for k, f, p in features.LAYERS["world/countries"].keys)
    assert keys["iso2"] == ("id", "iso:")  # ne:CLP stores France's FR in iso2


def test_an_item_two_features_share_stays_with_the_one_it_names():
    Feats = types.SimpleNamespace(  # noqa: N806
        fid=["world/admin1/ne:PYF-4963", "world/admin1/ne:PYF-4964"],
        group=["admin1"] * 2,
        country=["PF"] * 2,
        layer=["world/admin1"] * 2,
        stored=[[("en", "Windward Islands", "local")], [("en", "Leeward Islands", "local")]],
    )

    t = candidates.Table(Feats)
    for r in (0, 1):
        t.add(r, *Feats.stored[r][0][:2], "local", "pack:world", "stored")
        t.add(r, "en", "Windward Islands", "local", "wikidata", "qid<-ne")
        t.add(r, "fr", "Îles du Vent", "local", "wikidata", "qid<-ne")
        t.add(r, "en", "Windward Islands", "local", "geonames", "gn")  # the same wrong link
    lnk = types.SimpleNamespace(qid={f: ("Q1", "qid<-ne") for f in Feats.fid})
    assert checks.other_items(types.SimpleNamespace(T=t, feats=Feats, lnk=lnk)) == 1
    left = {(t.row[i], t.name[i]) for i in range(len(t)) if t.source[i] == "wikidata"}
    assert left == {(0, "Windward Islands"), (0, "Îles du Vent")}


def test_wikidata_labels_of_another_place_are_dropped():
    """GeoNames links Kolkata to Sealdah's item: no label of it agrees with Kolkata's names. A
    renamed place (Mysore) and one with an English name of its own (Cologne) keep theirs."""
    names = [("Kolkata", "IN"), ("Mysuru", "IN"), ("Köln", "DE")]
    Feats = types.SimpleNamespace(  # noqa: N806
        fid=[f"world/cities/geonames:{i}" for i in range(3)],
        stored=[[("und", n, "local")] for n, _ in names],
    )
    t = candidates.Table(Feats)
    wikidata = [
        {"en": "Sealdah", "hi": "सियालदह", "bn": "শিয়ালদহ", "te": "సీల్డా"},
        {"en": "Mysore", "hi": "मैसूर", "kn": "ಮೈಸೂರು", "ta": "மைசூர்"},
        {"en": "Cologne", "de": "Köln", "fr": "Cologne", "nl": "Keulen"},
    ]
    others = [
        {"en": "Kolkata", "hi": "कोलकाता", "bn": "কলকাতা", "te": "కోల్కతా"},
        {"en": "Mysuru", "hi": "मैसूर", "kn": "ಮೈಸೂರು", "ta": "மைசூர்"},
        {"de": "Köln", "fr": "Cologne", "nl": "Keulen"},
    ]
    for r, (theirs, ours) in enumerate(zip(wikidata, others, strict=True)):
        for tag, name in theirs.items():
            t.add(r, tag, name, "local", "wikidata", "qid<-gn")
        for tag, name in ours.items():
            t.add(r, tag, name, "local", "geonames", "gn")
    t.add(0, "und", "Sealdah", "alias", "geonames", "gn")  # GeoNames lists it: no evidence
    dropped = checks.other_labels(types.SimpleNamespace(T=t, feats=Feats))
    assert dropped == [("world/cities/geonames:0", "sealdah", "kolkata")]
    assert {r for r, s in zip(t.row, t.source, strict=True) if s == "wikidata"} == {1, 2}


def test_cldr_names_of_another_units_code_are_dropped():
    Feats = types.SimpleNamespace(  # noqa: N806
        fid=["world/admin1/iso:UG-114", "world/admin1/iso:AT-9"], group=["admin1"] * 2, country=["UG", "AT"]
    )

    t = candidates.Table(Feats)
    t.add(0, "und", "Mityana", "local", "pack:world", "stored")
    t.add(0, "en", "Mityana", "local", "naturalearth", "iso2_sub")
    t.add(0, "en", "Lyantonde", "local", "cldr", "iso2_sub")  # UG-114 is Lyantonde's code
    t.add(0, "fr", "Lyantonde", "local", "cldr~provisional", "iso2_sub")
    t.add(1, "de", "Wien", "local", "pack:world", "stored")
    t.add(1, "en", "Vienna", "local", "wikidata", "qid<-ne")
    t.add(1, "en", "Vienna", "local", "cldr", "iso2_sub")
    assert checks.other_codes(types.SimpleNamespace(T=t)) == 1
    assert {(t.row[i], t.name[i]) for i in range(len(t)) if t.source[i].startswith("cldr")} == {(1, "Vienna")}
    words = checks.resemble_key
    assert not checks.resembles({words("East Darfur")}, {words("Central Darfur")}, words=False)


def test_a_natural_earth_place_naming_another_place_is_dropped():
    Feats = types.SimpleNamespace(  # noqa: N806
        fid=["world/cities/geonames:731233", "world/cities/geonames:1816751", "world/cities/geonames:1"],
        group=["city"] * 3,
        country=["BG", "CN", "CN"],
        admin1=["BG-04", "CN-GS", "CN-GS"],
        stored=[[("und", "Gorna Oryahovitsa", "local")], [("und", "Beidao", "local")], []],
    )

    t = candidates.Table(Feats)
    # Natural Earth's Veliko Tarnovo carries Gorna Oryahovitsa's GeoNames id
    t.add(0, "und", "Gorna Oryahovitsa", "local", "pack:world", "stored")
    t.add(0, "bg", "Горна Оряховица", "local", "geonames", "gn")
    t.add(0, "en", "Veliko Tarnovo", "local", "naturalearth", "gn")
    t.add(0, "bg", "Велико Търново", "local", "naturalearth", "gn")
    # GeoNames gives Beidao the city's name in Chinese only: romanised, it is Tianshui
    t.add(1, "und", "Beidao", "local", "pack:world", "stored")
    t.add(1, "zh-Hans", "天水", "local", "geonames", "gn")
    t.add(1, "en", "Tianshui", "local", "naturalearth", "gn")
    # no names of its own to compare with: kept
    t.add(2, "en", "Lanzhou", "local", "naturalearth", "qid")
    dropped = checks.other_places_ne(types.SimpleNamespace(T=t, feats=Feats))
    assert dropped == [("world/cities/geonames:731233", "Gorna Oryahovitsa", "Veliko Tarnovo")]
    left = {(t.row[i], t.name[i]) for i in range(len(t)) if t.source[i] == "naturalearth"}
    assert left == {(1, "Tianshui"), (2, "Lanzhou")}
