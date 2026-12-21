"""Search over every name (#14): packbuild.searchnames rewrites a pack's search index with the
multilingual key form and a names table's names (a names pack's own index:
test_names_pack_search.py). On the synthetic world of tests/search (invented places, nothing
real)."""

import json

import pytest

from packbuild import names as index_names
from packbuild import searchnames
from placewise.packs import open_pack
from tests.packbuild.searchnames_kit import ROWS, build, tsv


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build(tmp_path_factory.mktemp("searchnames"))


def _exact(pack_dir, text):
    idx = open_pack(pack_dir).names
    c = idx.exact(text)
    return {(idx.layers[int(layer)], int(row)) for layer, row in zip(c.layer, c.row, strict=True)}


ALPHA = ("cities", 0)


def test_a_pack_with_no_location_names_is_linked_as_it_is(built, tmp_path):
    # world-postal: the names table names none of its features, and its index is kept whole
    _, world, _, _ = built
    names = tsv(tmp_path / "other.tsv.gz", [r for r in ROWS if r[0] == "other"])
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
