"""Search over every name (#14): packbuild.searchnames rewrites a pack's search index with the
multilingual key form and a names table's names, and writes a names pack's own index, which the
compiled search attaches to its target's. On the synthetic world of tests/search (invented
places, nothing real)."""

import gzip
import json

import numpy as np
import pytest

from packbuild import names as index_names
from packbuild import searchnames
from packbuild.pack3.convert import convert, section_list
from placewise import _core
from placewise.engine import Geocoder
from placewise.model.places import NAME_KINDS
from placewise.packs import open_pack, write_pack
from tests.search.search_kit import CREATED, world_layers, write_packs

# (pack, layer, id, region, tag, text, kind, source, where)
ROWS = [
    ("world", "cities", "geonames:1", "XA", "en", "Alpha City", "local", "cldr", "location"),
    ("world", "cities", "geonames:1", "XA", "ja", "アルファシティ", "local", "wikidata", "location"),
    ("world", "cities", "geonames:1", "XA", "ar", "مدينة ألفا", "local", "wikidata", "location"),
    ("world", "cities", "geonames:1", "XA", "ru", "Альфа-Сити", "official", "geonames", "location"),
    ("world", "cities", "geonames:1", "XA", "zh-Hant", "阿爾法灣市", "alias", "geonames", "location"),
    ("world", "cities", "geonames:1", "XA", "vi", "Thành phố Anpha", "local", "geonames", "location"),
    ("world", "cities", "geonames:1", "XA", "hi", "अल्फ़ा नगर", "local", "wikidata", "location"),
    ("world", "cities", "geonames:3", "XB", "de", "Betastadt", "local", "wikidata", "names"),
    ("world", "cities", "geonames:3", "XB", "zh-Hans", "贝塔镇", "local", "wikidata", "names"),
    ("world", "cities", "geonames:999", "XB", "de", "Nirgendwo", "local", "wikidata", "location"),
    ("other", "cities", "geonames:1", "XA", "de", "Anderswo", "local", "wikidata", "location"),
]


def _tsv(path, rows=ROWS):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("\t".join(searchnames.COLUMNS) + "\n")
        for r in rows:
            f.write("\t".join(r) + "\n")
    return path


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("searchnames")
    layers = world_layers()
    world = write_pack(
        root / "in", "world", "2026.11", layers, created=CREATED, names=index_names.for_pack("world", layers)
    )
    names = _tsv(root / "names-2026.11.tsv.gz")
    return root, world, names, searchnames.augment(world, names, root / "out")


def _exact(pack_dir, text):
    idx = open_pack(pack_dir).names
    c = idx.exact(text)
    return {(idx.layers[int(layer)], int(row)) for layer, row in zip(c.layer, c.row, strict=True)}


ALPHA = ("cities", 0)


def test_a_pack_with_no_location_names_is_linked_as_it_is(built, tmp_path):
    # world-postal: the names table names none of its features, and its index is kept whole
    _, world, _, _ = built
    names = _tsv(tmp_path / "other.tsv.gz", [r for r in ROWS if r[0] == "other"])
    out = searchnames.augment(world, names, tmp_path / "out")
    assert (out / "names" / "names.json").samefile(world / "names" / "names.json")


def test_an_index_from_columns_the_pack_lacks_is_refused(built, monkeypatch):
    # world-postal's codes come from a column only the build has (packbuild.postal.INDEX_ONLY):
    # rebuilt from the pack, the index would have none of them
    _, world, names, _ = built
    build = index_names.build

    def none(layers, specs):
        build(layers, specs)
        return index_names.NameData(**{c: [] for c in searchnames.NAME_COLUMNS})

    monkeypatch.setattr(index_names, "build", none)
    with pytest.raises(ValueError, match="columns the pack lacks"):
        searchnames.index_data(world, names)


@pytest.mark.parametrize(
    "text",
    ["Alpha City", "ALPHA CITY", "Ａｌｐｈａ Ｃｉｔｙ", "アルファシティ", "مدينة ألفا", "Альфа-Сити",
     "альфа сити", "阿爾法灣市", "阿尔法湾市", "阿爾法湾市", "Thành phố Anpha", "thanh pho anpha",
     "अल्फ़ा नगर"],
)  # fmt: skip
def test_every_location_name_finds_the_place(built, text):
    _, _, _, out = built
    assert ALPHA in _exact(out, text)


def test_other_names_enter_at_a_lower_rank_than_display_names(built):
    """The alias 阿爾法灣市 at OTHER_NAME_RANK of the city's rank; the local アルファシティ at its rank."""
    _, _, _, out = built
    idx = open_pack(out).names
    alias, local = idx.exact("阿爾法灣市"), idx.exact("アルファシティ")
    assert alias.rank[0] == pytest.approx(local.rank[0] * searchnames.OTHER_NAME_RANK)


def test_the_packs_own_names_keep_their_entry(built):
    """ "Alpha City", the pack's own name, keeps its kind and rank though the table has it too."""
    _, world, _, out = built
    before, after = open_pack(world).names.exact("Alpha City"), open_pack(out).names.exact("Alpha City")
    assert list(after.rank) == list(before.rank) and list(after.name_kind) == list(before.name_kind)


def test_only_the_first_display_name_of_a_tag_is_official():
    shown = set()
    row = dict(zip(searchnames.COLUMNS, ROWS[0], strict=True))
    second = {**row, "text": "Alpha", "source": "naturalearth"}
    assert searchnames._searched(row, shown) == ("official", 1.0)
    assert searchnames._searched(second, shown) == ("alias", searchnames.OTHER_NAME_RANK)
    assert searchnames._searched({**row, "tag": "fr"}, shown) == ("official", 1.0)


def test_the_augmented_index_is_nfkc1_and_the_original_latin1(built):
    _, world, _, out = built
    assert json.loads((out / "names" / "names.json").read_text())["keys"] == "nfkc1"
    assert "keys" not in json.loads((world / "names" / "names.json").read_text())
    # the original pack is untouched: its index finds none of the new names
    assert ALPHA not in _exact(world, "アルファシティ")
    assert ALPHA in _exact(world, "Alpha City")


def test_names_of_names_packs_other_packs_and_unknown_ids_are_left_out(built):
    _, _, _, out = built
    assert _exact(out, "Betastadt") == set()
    assert _exact(out, "Nirgendwo") == set()
    assert _exact(out, "Anderswo") == set()


def test_the_copy_verifies_and_keeps_every_other_file(built):
    _, world, _, out = built
    pack = open_pack(out)
    pack.verify()
    before = json.loads((world / "pack.json").read_text())["files"]
    after = json.loads((out / "pack.json").read_text())["files"]
    assert {k: v for k, v in before.items() if not k.startswith("names/")} == {
        k: v for k, v in after.items() if not k.startswith("names/")
    }


def test_the_inputs_record_goes_with_the_rewritten_pack(built, tmp_path):
    # packbuild.release checks a pack's inputs record beside it (.inputs/<name>-<version>.json)
    from packbuild import lockfile

    _, world, names, _ = built
    record = lockfile.inputs_path(world)
    record.parent.mkdir(exist_ok=True)
    record.write_text('{"inputs": []}')
    try:
        out = searchnames.augment(world, names, tmp_path / "out")
        assert lockfile.inputs_path(out).read_text() == '{"inputs": []}'
    finally:
        record.unlink()


def _languages(idx, found):
    return {(lang.tags, lang.script) for lang in map(idx.languages, found.entry.tolist())}


@pytest.mark.parametrize(
    ("text", "tags", "script"),
    [
        # the pack's own name: the table's row giving it adds its language and no entry
        ("Alpha City", ("en",), "Latn"),
        ("アルファシティ", ("ja",), "Jpan"),
        ("Альфа-Сити", ("ru",), "Cyrl"),
        ("阿爾法灣市", ("zh-Hant",), "Hani"),
        ("阿尔法湾市", ("zh-Hant",), "Hani"),  # its Han-folded key: the same entry
        ("Thành phố Anpha", ("vi",), "Latn"),
        ("Thanh pho Anpha", ("vi",), "Latn"),  # its accent-folded key
        ("अल्फ़ा नगर", ("hi",), "Deva"),
        ("Tinyville", ("und",), "Latn"),  # a name of the pack no source gives the language of
    ],
)
def test_each_entry_of_the_augmented_index_says_its_languages_and_script(built, text, tags, script):
    _, _, _, out = built
    idx = open_pack(out).names
    found = idx.exact(text)
    assert len(found) >= 1
    assert _languages(idx, found) == {(tags, script)}


def test_codes_have_no_language_and_the_original_index_records_none(built):
    _, world, _, out = built
    idx = open_pack(out).names
    assert _languages(idx, idx.codes("XA")) == {((), "Latn")}
    meta = json.loads((out / "names" / "names.json").read_text())
    assert meta["langs"] == ["ar", "en", "hi", "ja", "ru", "und", "vi", "zh-Hant"]
    original = open_pack(world).names
    assert original.languages(int(original.exact("Alpha City").entry[0])) is None


def test_codes_and_ids_still_found(built):
    _, _, _, out = built
    idx = open_pack(out).names
    assert len(idx.codes("XA")) >= 1
    assert len(idx.codes("geonames:1")) == 1


def _names_pack(root, world_dir, rows, tags=None, target=None):
    meta, sections = searchnames.names_pack_sections(target or world_dir, rows)
    manifest = {
        "schema": 3, "name": "world-names-misc", "version": "2026.11", "created": CREATED, "kind": "names",
        "covers": ["*"], "requires": ["world"], "fallback": [], "sources": [], "layers": {},
        "targets": {"cities": "world"}, "search": meta,
    }  # fmt: skip
    if tags is not None:  # the languages its names tables would have (none written here)
        kinds = list(NAME_KINDS)
        manifest["names"] = {
            "format": 1,
            "tags": tags,
            "kinds": kinds,
            "sources": [],
            "regions": [""],
            "layers": {},
        }
    out = root / "world-names-misc-2026.11.pw"
    _core.write_pw(json.dumps(manifest), section_list(sections), str(out))
    return out


def test_a_names_pack_index_keys_features_by_fid(built):
    _, _, names, out = built
    rows = list(searchnames.read_names(names, pack="world", where="names"))
    meta, sections = searchnames.names_pack_sections(out, rows)
    assert meta["keys"] == "nfkc1" and meta["layers"] == ["cities"] and meta["target"] == "world"
    assert set(sections["search/fid"].tolist()) == {searchnames._fid("geonames:3")}
    assert sections["search/fid"].dtype == np.uint64


def test_a_names_pack_index_says_each_entrys_languages_and_script(built):
    _, _, names, out = built
    rows = list(searchnames.read_names(names, pack="world", where="names"))
    rows.append({**rows[0], "tag": "nds", "text": "BETASTADT"})  # one key, two languages
    meta, sections = searchnames.names_pack_sections(out, rows)
    assert meta["langs"] == ["de", "nds", "zh-Hans"] and meta["scripts"] == ["Hani", "Latn"]
    keys = sections["search/name_keys"].decode("utf-8")
    assert keys == "betastadt贝塔镇"  # one entry each
    start = sections["search/lang_sets.start"].tolist()
    sets = sections["search/lang_sets"].tolist()
    entry_sets = [sets[start[s] : start[s + 1]] for s in sections["search/lang"].tolist()]
    assert [[meta["langs"][t] for t in s] for s in entry_sets] == [["de", "nds"], ["zh-Hans"]]
    assert [meta["scripts"][s] for s in sections["search/script"].tolist()] == ["Latn", "Hani"]


def test_the_names_pack_writer_indexes_its_tables_names(built):
    """packbuild.localnames.ship.packs._search over the writer's tables: {layer: {id: (region,
    [(tag, text, kind, source)])}}."""
    from packbuild.localnames.ship import packs

    _, _, _, out = built
    tables = {"cities": {"geonames:3": ("XB", [("de", "Betastadt", "local", "wikidata")])}}
    meta, sections = packs._search(out, tables)
    assert meta["entries"] >= 1 and set(sections["search/fid"].tolist()) == {searchnames._fid("geonames:3")}


def test_search_finds_a_place_by_a_names_pack_name(built, tmp_path):
    _, _, names, out = built
    rows = list(searchnames.read_names(names, pack="world", where="names"))
    names_pack = open_pack(_names_pack(tmp_path, out, rows))
    packs = [open_pack(out), *write_packs(tmp_path / "rest")[1:]]
    geo = Geocoder(packs=[*packs, names_pack])
    for text in ("Betastadt", "betastadt", "贝塔镇", "貝塔鎮"):
        found = geo.find(text)
        assert found and found[0].place.id == "geonames:3", text
    assert geo.find("Alpha City")[0].place.id == "town:alpha-city"
    # without the names pack, the translation is unknown
    assert not Geocoder(packs=packs).find("Betastadt")


def test_a_place_found_while_typing_keeps_its_own_names_score(built, tmp_path):
    # "Beta" types more of a translation's "Betat" than of "Beta Town", but the translation is
    # worth TRANSLATION_FACTOR: the place is found by its own name, as without the names pack
    _, _, _, out = built
    rows = [{"layer": "cities", "id": "geonames:3", "tag": "eo", "text": "Betat", "kind": "local"}]
    names_pack = open_pack(_names_pack(tmp_path, out, rows))
    packs = [open_pack(out), *write_packs(tmp_path / "rest")[1:]]

    def score(geo):
        return next(s.score for s in geo.find("Beta", prefix=True) if s.place.id == "geonames:3")

    assert score(Geocoder(packs=[*packs, names_pack])) == pytest.approx(score(Geocoder(packs=packs)))


def test_a_name_in_a_language_the_query_does_not_want_ranks_after_its_own(built, tmp_path):
    # Alpha City (1M people) by an Esperanto name "Farout Reef" would outscore the reef of that
    # name (100 people) even at x0.7; a language the query doesn't want ranks after every place's
    # own name, and one it wants counts as the place's own
    _, _, _, out = built
    rows = [{"layer": "cities", "id": "geonames:1", "tag": "eo", "text": "Farout Reef", "kind": "local"}]
    path = _names_pack(tmp_path, out, rows, tags=["eo"])
    packs = [open_pack(out), *write_packs(tmp_path / "rest")[1:]]
    geo = Geocoder(packs=[*packs, open_pack(path)])
    assert [e.place.id for e in geo.find("Farout Reef")][:2] == ["geonames:7", "geonames:1"]
    assert geo.find("Farout Reef", languages=["eo"])[0].place.id == "geonames:1"
    assert geo.find("Farout Reef", languages=["fr", "local"])[0].place.id == "geonames:7"


def test_names_packs_are_attached_once_per_session(built, tmp_path):
    # the names pack's entries are resolved to its target's rows, and the target layer's fid -> row
    # map built, on the first query; later queries reuse them
    _, _, names, out = built
    rows = list(searchnames.read_names(names, pack="world", where="names"))
    names_pack = open_pack(_names_pack(tmp_path, out, rows))
    packs = [open_pack(out), *write_packs(tmp_path / "rest")[1:]]
    geo = Geocoder(packs=[*packs, names_pack])
    assert geo.search.core.attach_builds() == 0
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    first = geo.search.core.attach_builds()
    assert first == 2  # the names pack's entries, and the target layer's fid -> row map
    assert geo.find("貝塔鎮")[0].place.id == "geonames:3"
    assert geo.find("Bet", prefix=True)
    assert geo.search.core.attach_builds() == first


@pytest.fixture(scope="module")
def published(built, tmp_path_factory):
    """The augmented world pack published (schema 3), and a names pack of it with its rows."""
    root = tmp_path_factory.mktemp("rows")
    _, _, names, out = built
    pw = root / "world-2026.11.pw"
    convert(out, pw, level=3)
    rows = list(searchnames.read_names(names, pack="world", where="names"))
    return pw, rows


def _rows_session(tmp_path, pw, names_pack):
    packs = [open_pack(pw), *write_packs(tmp_path / "rest")[1:]]
    return Geocoder(packs=[*packs, open_pack(names_pack)])


def _answers(geo):
    return [
        [(e.place.id, round(e.score, 6)) for e in geo.find(q, prefix=p)]
        for q, p in (
            ("Betastadt", False),
            ("贝塔镇", False),
            ("貝塔鎮", False),
            ("Bet", True),
            ("Alpha", True),
        )
    ]


def test_a_names_pack_carries_its_targets_rows(built, published, tmp_path):
    # search.rows names the published target; search/row is each entry's row in it, the target
    # layer having fewer than 65,536 rows: u2
    pw, rows = published
    _, _, _, out = built
    meta, sections = searchnames.names_pack_sections(out, rows)
    assert "rows" not in meta and "search/row" not in sections
    target = searchnames.Target(out, pw=pw)
    meta, sections = searchnames.names_pack_sections(target, rows)
    assert meta["rows"] == "world-2026.11"
    assert sections["search/row"].dtype == np.uint16
    ids = _core.Pack(str(pw)).ids("cities")
    assert {ids[r] for r in sections["search/row"].tolist()} == {"geonames:3"}


def test_a_names_pack_by_row_is_attached_without_building_anything(built, published, tmp_path):
    pw, rows = published
    _, _, _, out = built
    by_row = _names_pack(tmp_path, out, rows, target=searchnames.Target(out, pw=pw))
    (tmp_path / "joined").mkdir()
    joined = _names_pack(tmp_path / "joined", out, rows)
    geo = _rows_session(tmp_path, pw, by_row)
    assert _answers(geo) == _answers(_rows_session(tmp_path / "joined", pw, joined))
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == 0


@pytest.mark.parametrize("by_row", [True, False])
def test_search_reads_the_languages_of_the_published_and_attached_entries(built, published, tmp_path, by_row):
    pw, rows = published
    _, _, _, out = built
    names_pack = _names_pack(tmp_path, out, rows, target=searchnames.Target(out, pw=pw) if by_row else None)
    geo = _rows_session(tmp_path, pw, names_pack)
    core, host, own = geo.search.core, geo.search.host, open_pack(pw).names
    entry = int(own.exact("アルファシティ").entry[0])
    assert core.entry_languages(0, entry, host) == (["ja"], "Jpan")
    # the names pack's entries follow the world pack's own: betastadt, then 贝塔镇
    assert core.entry_languages(0, len(own), host) == (["de"], "Latn")
    assert core.entry_languages(0, len(own) + 1, host) == (["zh-Hans"], "Hani")
    assert core.entry_languages(0, len(own) + 2, host) is None


def test_rows_for_another_version_are_joined_on_fid(built, published, tmp_path):
    pw, rows = published
    _, _, _, out = built
    meta, sections = searchnames.names_pack_sections(searchnames.Target(out, pw=pw), rows)
    meta["rows"] = "world-2026.10"
    path = _write_names(tmp_path, meta, sections)
    geo = _rows_session(tmp_path, pw, path)
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == 2  # the join, as without rows


def test_rows_whose_feature_ids_disagree_fall_back_to_the_join(built, published, tmp_path):
    # the same name and version built again with its rows in another order: the entry's fid isn't
    # its row's, so the names pack is joined on fid and answers as before
    pw, rows = published
    _, _, _, out = built
    meta, sections = searchnames.names_pack_sections(searchnames.Target(out, pw=pw), rows)
    count = len(_core.Pack(str(pw)).ids("cities"))
    sections["search/row"] = ((sections["search/row"].astype(np.int64) + 1) % count).astype(np.uint16)
    path = _write_names(tmp_path, meta, sections)
    geo = _rows_session(tmp_path, pw, path)
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == 2
    assert geo.find("贝塔镇")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == 2


def _write_names(root, meta, sections):
    manifest = {
        "schema": 3, "name": "world-names-misc", "version": "2026.11", "created": CREATED, "kind": "names",
        "covers": ["*"], "requires": ["world"], "fallback": [], "sources": [], "layers": {},
        "targets": {"cities": "world"}, "search": meta,
    }  # fmt: skip
    out = root / "world-names-misc-2026.11.pw"
    _core.write_pw(json.dumps(manifest), section_list(sections), str(out))
    return out
