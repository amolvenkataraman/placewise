"""packbuild.excluded_names: a built pack that gives a place a name placewise-data excludes is found,
wherever the pack has it, and no release carries one."""

import gzip

import pytest
from test_release import _pack, _plan_for, _release, exclude_names, lock  # noqa: F401 - lock: an autouse fixture
from test_release_coverage import add_computed_report

from packbuild import excluded_names
from packbuild.localnames.ship.tables import COLUMNS
from packbuild.pack3 import names as nm
from packbuild.pack3.convert import convert
from placewise.packs import LayerData, NameData, write_pack

BAD = "Taiwan Province, PRC"
EXCLUDED = {"iso:TW": [BAD]}
CREATED = "2026-12-01T00:00:00Z"


def _world(out, aliases="", indexed=()):
    """Two countries; iso:TW has `aliases` in its column, and the names `indexed` in the index."""
    columns = {"id": ["iso:TW", "iso:CN"], "name": ["Taiwan", "China"], "aliases": [aliases, BAD]}
    layer = LayerData("countries", "point", columns, ("geonames",), lat=[1.0, 2.0], lon=[3.0, 4.0])
    rows = [("Taiwan", "countries", 0, "country", 0.9, "official")]
    rows += [(n, "countries", 0, "country", 0.9, "alias") for n in indexed]
    return write_pack(out, "world", "2026.12", [layer], created=CREATED, names=NameData.from_rows(rows))


def test_an_alias_column_is_checked_for_its_own_place_only(tmp_path):
    clean = _world(tmp_path / "a", "Formosa|Chinese Taipei")
    assert excluded_names.problems(clean, EXCLUDED) == []  # China's row isn't iso:TW's
    for n, text in enumerate((BAD, "taiwan province, prc")):  # one name where case is ignored (macOS)
        [found] = excluded_names.problems(_world(tmp_path / str(n), f"Formosa|{text}"), EXCLUDED)
        assert found == f"world-2026.12: countries/aliases gives iso:TW the excluded name {text!r}"


def test_the_search_index_is_checked(tmp_path):
    [found] = excluded_names.problems(_world(tmp_path, indexed=[BAD]), EXCLUDED)
    assert "the search index finds iso:TW" in found


def _names_file(path, tag, text):
    rows = [
        ("world", "countries", "iso:TW", "", "en", "Taiwan", "local", "cldr", "location"),
        ("world", "countries", "iso:TW", "", tag, text, "alias", "geonames", "location"),
        ("world", "countries", "iso:CN", "", "en", "China", "local", "cldr", "location"),
    ]
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.writelines("\t".join(r) + "\n" for r in (COLUMNS, *rows))
    return path


@pytest.mark.parametrize("tag", ["en", "und", "ms"])
def test_a_names_table_is_checked_in_every_language(tmp_path, tag):
    for text, count in (("Formosa", 0), (BAD, 1)):
        tables = nm.read(_names_file(tmp_path / f"{count}.tsv.gz", tag, text), {"world"}, where="location")
        out = tmp_path / f"world-{count}.pw"
        convert(_world(tmp_path / f"built-{count}"), out, names=(tables["world"], {}, {}))
        found = excluded_names.problems(out, EXCLUDED)
        assert len(found) == count and all("names table gives iso:TW" in p for p in found)


def test_a_release_refuses_a_pack_with_an_excluded_name(tmp_path):
    packs = [_pack(tmp_path / "out", "world", sources=("naturalearth",))]
    exclude_names(tmp_path, ("synthetic:world:0", "Nowhere"))
    _release(packs, tmp_path / "ok")
    exclude_names(tmp_path, ("synthetic:world:0", "Spot A"))
    with pytest.raises(ValueError, match="excluded name"):
        _release(packs, tmp_path / "release")
    assert not (tmp_path / "release").exists()


def test_a_planned_release_needs_the_list(tmp_path):
    add_computed_report(tmp_path)
    packs = [_pack(tmp_path / "out", "world", sources=("naturalearth",))]
    plan = _plan_for(packs, tmp_path / "plan.json")
    exclude_names(tmp_path).unlink()
    with pytest.raises(ValueError, match="names it excludes"):
        _release(packs, tmp_path / "release", plan=plan)
