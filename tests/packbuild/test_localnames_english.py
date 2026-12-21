"""packbuild.localnames.english: English names for the features without one (the English-name
gap): linking by name and place, the build's romanised fallback and the gap's measure."""

import gzip
import json

import pytest

from packbuild.localnames import candidates, features
from packbuild.localnames.english import fallback, gap, nearby, schemes
from packbuild.localnames.english.schemes import cyrillic, hangul, kana
from packbuild.localnames.sources import wikidata

SETTLEMENT, CITY_CLASS, PARK_CLASS = "Q486972", "Q515", "Q22698"
CLASSES = {"Q486972": {"Q486972", "Q515"}, "Q56061": {"Q56061"}, "Q15642541": {"Q15642541"},
           "Q473972": {"Q473972"}, "Q22698": {"Q22698"}}  # fmt: skip


def _features(rows):
    out = features.Features()
    for fid, group, country, lat, lon, population in rows:
        out.fid.append(fid)
        out.group.append(group)
        out.layer.append(fid.rsplit("/", 1)[0])
        out.country.append(country)
        out.admin1.append("")
        out.lat.append(lat)
        out.lon.append(lon)
        out.population.append(population)
        out.keys.append({})
        out.stored.append([])
    return out


SANSHA = ("world/cities/geonames:12382279", "city", "CN", 16.8333, 112.3333, 2000)
LIUZHI = ("world/cities/geonames:10020191", "city", "CN", 26.2149, 105.4712, 1000)


def _table(feats, rows):
    t = candidates.Table(feats)
    for r, tag, name, kind in rows:
        t.add(r, tag, name, kind, "test", "stored")
    return t


# --- linking by name and place -------------------------------------------------------------------


def test_wikidata_languages_of_a_name():
    assert nearby.wiki_languages("zh-Hans-CN", ()) == ["zh", "zh-hans", "zh-cn"]
    assert nearby.wiki_languages("zh-Hant", ()) == ["zh", "zh-hant", "zh-tw", "zh-hk"]
    assert nearby.wiki_languages("und", ["pt", "zh-Hans"]) == ["pt", "zh", "zh-hans", "zh-cn"]
    assert nearby.wiki_languages("ru", ()) == ["ru"]


def test_only_features_without_english_and_without_an_item_are_looked_up():
    feats = _features([SANSHA, LIUZHI, ("world/cities/geonames:1", "city", "CN", 30, 110, 0)])
    t = _table(feats, [(0, "zh-Hans", "三沙市", "local"), (0, "und", "Sansha", "local"),
                       (1, "zh-Hans", "六枝", "local"), (1, "en", "Liuzhi", "local"),
                       (2, "zh-Hans", "某地", "local"), (2, "zh-Hans", "别名", "alias")])  # fmt: skip
    keys = nearby.keys_for(feats, t, {"CN": ["zh-Hans"]}, linked_rows={2})
    assert set(keys) == {0}
    assert {"三沙市@zh", "三沙市@zh-cn", "三沙市@mul", "Sansha@zh", "Sansha@en"} <= keys[0]


def _found(*items):
    return {k: [(q, at, ccs, cls, en, mul)] for k, q, at, ccs, cls, en, mul in items}


def test_an_item_matches_in_the_country_near_enough_and_of_a_place_class():
    feats = _features([SANSHA])
    keys = {0: {"三沙市@zh"}}
    good = ("三沙市@zh", "Q264818", (16.8342, 112.3375), {"CN"}, {CITY_CLASS}, "Sansha", None)
    assert nearby.match(feats, keys, _found(good), CLASSES) == {0: ("Q264818", "Sansha")}
    far = (*good[:2], (18.0, 112.3375), *good[3:])
    assert nearby.match(feats, keys, _found(far), CLASSES) == {}
    abroad = (*good[:3], {"VN"}, *good[4:])
    assert nearby.match(feats, keys, _found(abroad), CLASSES) == {}
    a_park = (*good[:4], {PARK_CLASS}, *good[5:])
    assert nearby.match(feats, keys, _found(a_park), CLASSES) == {}
    no_english = (*good[:5], None, "三沙市")
    assert nearby.match(feats, keys, _found(no_english), CLASSES) == {}
    mul_only = (*good[:5], None, "Sansha")  # a mul label is no English name
    assert nearby.match(feats, keys, _found(mul_only), CLASSES) == {}
    a_district = (*good[:4], {"Q56061"}, *good[5:])  # a city takes no district's item
    assert nearby.match(feats, keys, _found(a_district), CLASSES) == {}
    district_label = (*good[:5], "Sansha District", None)  # nor one labelled as a district
    assert nearby.match(feats, keys, _found(district_label), CLASSES) == {}
    named_so = {0: {"三沙市@zh", "Sansha District@en"}}
    found = {k: [(*good[1:5], "Sansha District", None)] for k in named_so[0]}
    assert nearby.match(feats, named_so, found, CLASSES) == {0: ("Q264818", "Sansha District")}
    assert nearby.match(feats, keys, _found(a_district), CLASSES) == {}


def test_two_items_or_two_features_or_an_item_already_taken_link_nothing():
    feats = _features([SANSHA, (*SANSHA[:1], *SANSHA[1:])])
    feats.fid[1] = "world/cities/geonames:2"
    item = ("三沙市@zh", "Q1", (16.83, 112.33), {"CN"}, {CITY_CLASS}, "Sansha", None)
    other = ("三沙市@zh", "Q2", (16.84, 112.34), {"CN"}, {CITY_CLASS}, "Sansha Too", None)
    found = {"三沙市@zh": [item[1:], other[1:]]}
    assert nearby.match(feats, {0: {"三沙市@zh"}}, found, CLASSES) == {}
    # one item two features of the layer take
    assert nearby.match(feats, {0: {"三沙市@zh"}, 1: {"三沙市@zh"}}, _found(item), CLASSES) == {}
    # an item another feature of the layer is linked to already
    linked = {"world/cities": {"Q1"}}
    assert nearby.match(feats, {0: {"三沙市@zh"}}, _found(item), CLASSES, linked) == {}


def test_the_nearby_and_classes_pages_are_read(tmp_path):
    folder = tmp_path / "nearby"
    folder.mkdir()
    (folder / "page-0000.tsv").write_text(
        "?name\t?q\t?point\t?ccs\t?classes\t?label_en\t?label_mul\n"
        '"三沙市"@zh\t"Q264818"\tPOINT(112.3375 16.834167)\t"CN"\t"Q748149 Q515"\t"Sansha"@en\t\n',
        encoding="utf-8",
    )
    (row,) = wikidata.read_nearby(folder)
    assert row == ("三沙市@zh", "Q264818", (16.834167, 112.3375), {"CN"}, {"Q748149", "Q515"}, "Sansha", None)
    assert wikidata.literal('Say "hi"@en') == '"Say \\"hi\\""@en'
    assert "VALUES ?name" in wikidata.queries(wikidata.NEARBY, ["三沙市@zh"])[0]
    cls = tmp_path / "classes"
    cls.mkdir()
    (cls / "page-0000.tsv").write_text('?root\t?c\n"Q486972"\t"Q515"\n', encoding="utf-8")
    assert wikidata.read_classes(cls) == {"Q486972": {"Q486972", "Q515"}}


# --- the romanisation schemes --------------------------------------------------------------------


def test_hanyu_pinyin_place_names():
    pytest.importorskip("pypinyin")
    from packbuild.localnames.english.schemes import han

    assert han.romanize("三沙市") == "Sansha Shi"
    assert han.romanize("六枝") == "Liuzhi"
    assert han.romanize("西安市") == "Xi'an Shi"
    assert han.romanize("沙县") == "Sha Xian"
    assert han.romanize("绿园区") == "Lüyuan Qu"
    assert han.romanize("長安", simplify=lambda t: t.replace("長", "长")) == "Chang'an"
    assert han.romanize("新營區", taiwan=True) == "Xinying District"
    assert han.romanize("Sansha") is None
    assert han.romanize("\U00031350") is not None  # CJK Extension H is Han


@pytest.mark.parametrize(
    ("text", "language", "out"),
    [
        ("Петровское", "ru", "Petrovskoye"),
        ("Ёлкино", "ru", "Yolkino"),
        ("Подъездная", "ru", "Podyezdnaya"),
        ("Салгани", "uk", "Salhany"),
        ("Згурівка", "uk", "Zghurivka"),
        ("Київ", "uk", "Kyiv"),
        ("Ізюм", "uk", "Izium"),
        ("Зелений Гай", "uk", "Zelenyi Hai"),  # е was left in Cyrillic (Zеlеnyi Hai)
        ("София", "bg", "Sofia"),
        ("Шумадија", "sr", "Šumadija"),
        ("Ѓорче Петров", "mk", "Gjorche Petrov"),
        ("Сукпак", "kk", None),
    ],
)
def test_cyrillic_by_language(text, language, out):
    assert cyrillic.romanize(text, language) == out


@pytest.mark.parametrize(
    ("language", "alphabet"),
    [
        ("ru", "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"),
        ("uk", "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя"),
        ("bg", "абвгдежзийклмнопрстуфхцчшщъьюя"),
        ("sr", "абвгдђежзијклљмнњопрстћуфхцчџш"),
        ("mk", "абвгдѓежзѕијклљмнњопрстќуфхцчџш"),
    ],
)
def test_every_letter_of_an_alphabet_becomes_latin(language, alphabet):
    import unicodedata

    for text in (alphabet, alphabet.upper(), " ".join(alphabet)):
        out = cyrillic.romanize(text, language)
        assert all("LATIN" in unicodedata.name(c) for c in out if c.isalpha()), (language, out)


@pytest.mark.parametrize(
    ("text", "out"),
    [("거제", "Geoje"), ("유성", "Yuseong"), ("신라", "Silla"), ("종로구", "Jongno-gu"),
     ("하회동", "Hahoe-dong"), ("대구", "Daegu"), ("부산광역시", "Busan-gwangyeoksi")],
)  # fmt: skip
def test_revised_romanization(text, out):
    assert hangul.romanize(text) == out


def test_hepburn_for_kana_only():
    assert kana.romanize("さっぽろ") == "Sapporo"
    assert kana.romanize("トウキョウ") == "Tokyo"
    assert kana.romanize("ひばりがおか") == "Hibarigaoka"
    assert kana.romanize("ひばりが丘") is None


def test_the_scheme_by_script_and_region():
    assert schemes.choose("Сукпак", "ru", "RU-TY") == ("bgn-pcgn-ru", "Sukpak")
    assert schemes.choose("하회동", "ko", "KR") == ("rr-2000", "Hahoe-dong")
    assert schemes.choose("圣淘沙", "zh-Hans", "SG") is None
    assert schemes.choose("하회동", "ko", "KP") is None
    assert schemes.choose("宋皇臺", "zh-Hant", "HK") is None
    assert schemes.choose("نصرت آباد", "fa", "IR") is None
    assert schemes.choose("ทับปุด", "th", "TH") is None


# --- the fallback and its classes ----------------------------------------------------------------


def _e(tag, text, kind="local", source="geonames", where="location"):
    return (tag, text, kind, source, where)


def test_a_source_romanisation_in_another_script_is_none():
    # GeoNames tags 巴蒂法 (Batifa, Iraq) zh-Latn-pinyin
    entries = [_e("ar", "باطوفة"), _e("zh-Latn-pinyin", "巴蒂法")]
    assert fallback.find(entries, "IQ") is None


def test_a_source_romanisation_is_the_fallback_before_the_build_s():
    entries = [_e("und", "Sansha", source="pack:world"), _e("zh-Hans", "三沙市")]
    out, cls = fallback.extend(entries, "CN")
    assert cls == fallback.SOURCE
    assert out[0] == ("en", "Sansha", "transliteration", "pack:world", "location")
    romaji = _e("ja-Latn", "Akamura", "transliteration", "japanpost-ken-all-rome", "names")
    national = [_e("ja", "赤村"), romaji, _e("und", "Aka", source="pack:world")]
    assert fallback.find(national, "JP") == ("Aka", "pack:world")
    assert fallback.find(national[:2], "JP") == ("Akamura", "japanpost-ken-all-rome")
    # a Ukrainian name: the national system before GeoNames' (0060)
    ukrainian = [_e("uk", "Салгани"), _e("und", "Salgany", source="pack:world")]
    assert fallback.find(ukrainian, "UA") == ("Salhany", "romanized:ua-national-2010")


def test_the_build_romanises_what_no_source_does():
    out, cls = fallback.extend([_e("ru", "Сукпак"), _e("und", "Сукпак", "alias")], "RU")
    assert cls == fallback.COMPUTED
    assert ("en", "Sukpak", "transliteration", "romanized:bgn-pcgn-ru", "location") in out
    assert fallback.classify(out) == fallback.COMPUTED


def test_english_latin_and_missing():
    assert fallback.extend([_e("en", "Beijing"), _e("zh-Hans", "北京市")], "CN")[1] == fallback.ENGLISH
    assert fallback.extend([_e("pt", "Santa Matilde"), _e("und", "Santa Matilde")], "BR")[1] == fallback.LATIN
    assert fallback.extend([_e("fa", "زنگی آباد"), _e("und", "زنگی آباد")], "IR")[1] == fallback.MISSING
    # an English alias is no English name; the fallback goes after it, by tag
    out, cls = fallback.extend(
        [_e("de", "X", where="names"), _e("en", "Y", "alias"), _e("ru", "Сукпак")], "RU"
    )
    assert cls == fallback.COMPUTED and [e[0] for e in out] == ["de", "en", "en", "ru"]
    assert out[2][2] == "transliteration"


def test_the_gap_by_class_and_country(tmp_path):
    feats = _features([SANSHA, LIUZHI, ("world/cities/geonames:3", "city", "BR", -1, -50, 500)])
    names = tmp_path / "names.tsv.gz"
    rows = [
        ("world", "cities", "geonames:12382279", "CN", "en", "Sansha", "transliteration", "pack:world"),
        ("world", "cities", "geonames:12382279", "CN", "zh-Hans", "三沙市", "local", "geonames"),
        ("world", "cities", "geonames:10020191", "CN", "en", "Liuzhi", "local", "wikidata"),
        ("world", "cities", "geonames:3", "BR", "pt", "Santa Matilde", "local", "geonames"),
    ]
    with gzip.open(names, "wt", encoding="utf-8") as f:
        f.write("pack\tlayer\tid\tregion\ttag\ttext\tkind\tsource\twhere\n")
        f.writelines("\t".join((*r, "location")) + "\n" for r in rows)
    cands = tmp_path / "candidates.tsv.gz"
    with gzip.open(cands, "wt", encoding="utf-8") as f:
        f.write("fid\tgroup\tcountry\ttag\tname\tkind\tsource\tmethod\n")
        f.write(f"{LIUZHI[0]}\tcity\tCN\ten\tLiuzhi\tlocal\twikidata\t{nearby.METHOD}\n")
    section = gap.measure(names, feats, cands)
    world = section["world"]
    assert world["features"] == {"english": 1, "source": 1, "romanized": 0, "latin": 1, "missing": 0}
    assert world["population"] == {
        "english": 1000,
        "source": 2000,
        "romanized": 0,
        "latin": 500,
        "missing": 0,
    }
    assert world["english_by_name_and_place"] == 1
    assert section["countries"]["CN"]["features"]["source"] == 1
    out_json, out_md = tmp_path / "2026.12.json", tmp_path / "2026.12.md"
    out_json.write_text(json.dumps({"data_version": "2026.12"}), encoding="utf-8")
    out_md.write_text("# Coverage\n", encoding="utf-8")
    gap.add_to(out_json, out_md, section, "2026.12")
    gap.add_to(out_json, out_md, section, "2026.12")  # replaces, not appends
    assert json.loads(out_json.read_text(encoding="utf-8"))[gap.SECTION]["world"] == world
    md = out_md.read_text(encoding="utf-8")
    assert md.startswith("# Coverage") and md.count("## English names") == 1 and "| CN |" in md


def test_every_release_reports_the_gap(tmp_path):
    from packbuild import release_notes

    missing = release_notes.english_notes(tmp_path / "2026.12.json")
    assert "not measured" in missing
    doc = {gap.SECTION: {"world": {"features": {"english": 3, "source": 1, "romanized": 0, "latin": 0,
                                                "missing": 0}}}}  # fmt: skip
    (tmp_path / "2026.12.json").write_text(json.dumps(doc), encoding="utf-8")
    line = release_notes.english_notes(tmp_path / "2026.12.json")
    assert "English-name gap (4 named features): english 3 (75.0%), source 1 (25.0%)" in line


def test_an_english_alias_of_the_same_text_gives_way():
    entries = [
        _e("ar", "عنيزة"),
        _e("en", "Unaizah", "alias", "geonames"),
        _e("und", "Unaizah", source="pack:world"),
    ]
    out, cls = fallback.extend(entries, "SA")
    assert cls == fallback.SOURCE
    assert [e[:3] for e in out if e[0] == "en"] == [("en", "Unaizah", "transliteration")]


@pytest.mark.parametrize(
    ("old", "new", "tag", "kind", "source", "cls"),
    [
        ("Turkish Republic of Northern Cyprus", "Northern Cyprus", "en", "official", "override", "curated"),
        ("Sao Tome and Principe", "São Tomé and Príncipe", "en", "local", "cldr", "cldr"),
        ("Lima", "Lima", "en", "local", "naturalearth", "naturalearth"),
        ("Sansha", "Sansha Shi", "en", "transliteration", "romanized:hanyu-pinyin", "fallback"),
        ("Pilsen", "Plzeň", "cs", "local", "wikidata", "local"),
        ("Côte d'Ivoire", "Côte d’Ivoire", "en", "local", "wikidata", "spelling"),
        ("Gulf St Vincent", "Gulf St. Vincent", "en", "local", "wikidata", "spelling"),
        ("Lisboa", "Lisbon", "en", "local", "wikidata", "english"),
        ("Twin Lakes ​", "Twin Lakes", "en", "official", "pack:usa-parks-local", "pack"),
    ],
)
def test_english_diff_classes(old, new, tag, kind, source, cls):
    from packbuild.localnames.english import diff

    assert diff.classify(old, new, tag, kind, source) == cls
