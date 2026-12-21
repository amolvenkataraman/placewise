"""A names pack's own search index (packbuild.localnames.ship.search), which the compiled search
attaches to its target's: by fid, or by the published target's rows. On the synthetic world of
tests/search (invented places, nothing real)."""

import hashlib
import json

import numpy as np
import pytest

from packbuild import searchnames
from packbuild.localnames.ship import search as ship_search
from packbuild.pack3.convert import convert, section_list
from placewise import _core
from placewise.engine import Geocoder
from placewise.model.places import NAME_KINDS
from placewise.packs import open_pack
from tests.packbuild.searchnames_kit import build
from tests.search.search_kit import CREATED, write_packs


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build(tmp_path_factory.mktemp("searchnames"))


def _names_pack(root, world_dir, rows, tags=None, target=None):
    meta, sections = ship_search.names_pack_sections(target or world_dir, rows)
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
    meta, sections = ship_search.names_pack_sections(out, rows)
    assert meta["keys"] == "nfkc1" and meta["layers"] == ["cities"] and meta["target"] == "world"
    assert set(sections["search/fid"].tolist()) == {ship_search.fid_of("geonames:3")}
    assert sections["search/fid"].dtype == np.uint64


def test_a_names_pack_index_says_each_entrys_languages_and_script(built):
    _, _, names, out = built
    rows = list(searchnames.read_names(names, pack="world", where="names"))
    rows.append({**rows[0], "tag": "nds", "text": "BETASTADT"})  # one key, two languages
    meta, sections = ship_search.names_pack_sections(out, rows)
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
    assert meta["entries"] >= 1 and set(sections["search/fid"].tolist()) == {ship_search.fid_of("geonames:3")}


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
    meta, sections = ship_search.names_pack_sections(out, rows)
    assert "rows" not in meta and "search/row" not in sections
    target = ship_search.Target(out, pw=pw)
    meta, sections = ship_search.names_pack_sections(target, rows)
    assert meta["rows"] == "world-2026.11"
    # the target by content: each of its layers' fid section hash, as the directory records it
    fid = _core.Pack(str(pw)).section("cities/fid")
    assert meta["rows_fid_sha256"] == {"cities": hashlib.sha256(fid).hexdigest()}
    assert meta["layers"] == ["cities"]
    assert sections["search/row"].dtype == np.uint16
    ids = _core.Pack(str(pw)).ids("cities")
    assert {ids[r] for r in sections["search/row"].tolist()} == {"geonames:3"}


def test_a_names_pack_by_row_is_attached_without_building_anything(built, published, tmp_path):
    pw, rows = published
    _, _, _, out = built
    by_row = _names_pack(tmp_path, out, rows, target=ship_search.Target(out, pw=pw))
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
    names_pack = _names_pack(tmp_path, out, rows, target=ship_search.Target(out, pw=pw) if by_row else None)
    geo = _rows_session(tmp_path, pw, names_pack)
    core, host, own = geo.search.core, geo.search.host, open_pack(pw).names
    entry = int(own.exact("アルファシティ").entry[0])
    assert core.entry_languages(0, entry, host) == (["ja"], "Jpan")
    # the names pack's entries follow the world pack's own: betastadt, then 贝塔镇
    assert core.entry_languages(0, len(own), host) == (["de"], "Latn")
    assert core.entry_languages(0, len(own) + 1, host) == (["zh-Hans"], "Hani")
    assert core.entry_languages(0, len(own) + 2, host) is None


def test_rows_for_the_same_content_are_read_whatever_its_version(built, published, tmp_path):
    # a release lists the target under another name-version than the names pack was built
    # against, but its fid columns are those bytes: rows are read, nothing is joined
    pw, rows = published
    _, _, _, out = built
    meta, sections = ship_search.names_pack_sections(ship_search.Target(out, pw=pw), rows)
    meta["rows"] = "world-2026.10"
    path = _write_names(tmp_path, meta, sections)
    geo = _rows_session(tmp_path, pw, path)
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == 0


def test_rows_for_the_same_content_are_read_from_the_inflated_target(built, published, tmp_path):
    # the installed form keeps every section's hash, so the content key still matches
    pw, rows = published
    _, _, _, out = built
    path = _names_pack(tmp_path, out, rows, target=ship_search.Target(out, pw=pw))
    inflated = tmp_path / "inflated" / pw.name
    inflated.parent.mkdir()
    _core.Pack(str(pw)).inflate(str(inflated))
    assert _core.Pack(str(inflated)).inflated
    geo = _rows_session(tmp_path, inflated, path)
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == 0


def test_rows_for_other_content_are_joined_on_fid_whatever_their_version(built, published, tmp_path):
    # the same name and version, but the fid columns the rows are for are not the open target's
    pw, rows = published
    _, _, _, out = built
    meta, sections = ship_search.names_pack_sections(ship_search.Target(out, pw=pw), rows)
    meta["rows_fid_sha256"] = {"cities": "0" * 64}
    path = _write_names(tmp_path, meta, sections)
    geo = _rows_session(tmp_path, pw, path)
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == 2  # the join, as without rows


@pytest.mark.parametrize(("version", "builds"), [("world-2026.11", 0), ("world-2026.10", 2)])
def test_a_names_pack_built_before_the_content_key_is_matched_by_name_and_version(
    built, published, tmp_path, version, builds
):
    pw, rows = published
    _, _, _, out = built
    meta, sections = ship_search.names_pack_sections(ship_search.Target(out, pw=pw), rows)
    del meta["rows_fid_sha256"]
    meta["rows"] = version
    path = _write_names(tmp_path, meta, sections)
    geo = _rows_session(tmp_path, pw, path)
    assert geo.find("Betastadt")[0].place.id == "geonames:3"
    assert geo.search.core.attach_builds() == builds


def test_rows_whose_feature_ids_disagree_fall_back_to_the_join(built, published, tmp_path):
    # the same name and version built again with its rows in another order: the entry's fid isn't
    # its row's, so the names pack is joined on fid and answers as before
    pw, rows = published
    _, _, _, out = built
    meta, sections = ship_search.names_pack_sections(ship_search.Target(out, pw=pw), rows)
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
