"""The names prototype (packbuild.localnames): tags, scripts, readers, joins and analysis, on
small made-up inputs; nothing here touches the network or the archive."""

import gzip
import struct
import types

import pytest

from packbuild.localnames import analysis, candidates, tags
from packbuild.localnames.sources import wikidata
from packbuild.localnames.sources.readers import dbf_records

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
     ("서울", "Hang"), ("서울特別市", "Kore"), ("القاهرة", "Arab"), ("123", ""), ("Paris Москва", "")],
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
    local = analysis.Local(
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
    local = analysis.Local({"JP": ["ja"]}, CANON.likely)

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
    local = analysis.Local({"CN": ["zh-Hans"], "CN-XZ": ["bo", "zh-Hans"]}, CANON.likely)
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
