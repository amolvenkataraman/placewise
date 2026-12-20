"""The OpenStreetMap -sa packs' builder (packbuild.osm.sa, placewise-data#10): which levels ship, the
units kept (claims, stand-ins), the packs' layers and notices, and the release's share-alike
checks. The extracts themselves are read by hand (packbuild/docs/packs.md)."""

import json

import numpy as np
import pytest

from packbuild import datasets, release_checks, release_notes
from packbuild.osm import extract, report, sa
from placewise.attribution import load_sources
from placewise.packs import open_pack

DATA = datasets.root().parent  # placewise-data


def _square(x, y, size=1.0):
    return [[np.array([(x, y), (x + size, y), (x + size, y + size), (x, y + size), (x, y)], dtype=float)]]


def _area(osm_id, level, polygons, **tags):
    return extract.Area(osm_id, level, {"name": f"u{osm_id}", **tags}, polygons)


def test_a_unit_claimed_by_another_country_is_left_out():
    assert not sa.claimed_elsewhere({}, "RU")
    assert not sa.claimed_elsewhere({"claimed_by": "RU", "disputed_by": "UA"}, "RU")
    assert sa.claimed_elsewhere({"claimed_by": "UA", "disputed_by": "RU"}, "RU")
    assert not sa.claimed_elsewhere({"claimed_by": "UA;RU"}, "RU")


def test_a_stand_in_counts_only_where_no_unit_of_the_level_holds_it():
    mapped = [_area(1, 6, _square(0, 0)), _area(2, 6, _square(1, 0))]
    inside, outside = _area(3, 5, _square(0.2, 0.2, 0.5)), _area(4, 5, _square(5, 5))
    got = sa.units_of("RU", 2, {6: mapped, 5: [inside, outside]})
    assert [u.id for u in got] == ["osm:r1", "osm:r2", "osm:r4"]
    assert got[0].names == {"und": "u1"} and got[0].country == "RU"
    # English first where OpenStreetMap has it; an unnamed unit is no answer
    named = _area(5, 6, _square(9, 9), **{"name:en": "Five"})
    nameless = extract.Area(6, 6, {}, _square(9, 0))
    (five,) = sa.units_of("NI", 2, {6: [named, nameless]})
    assert five.names == {"en": "Five", "und": "u5"}


def test_the_shipped_levels_are_the_decision():
    assert sorted(sa.SHIP) == ["AL", "CN", "DZ", "HK", "IL", "IN", "IR", "JO", "MA", "MO", "NI", "RU", "XK"]
    assert "TW" not in sa.SHIP  # NLSC's townships and villages (twn) are attribution-only
    assert sa.SHIP["IN"] == (2, 3) and sa.SHIP["CN"] == (3,)  # India's districts: the maintainer's call
    for code, lvs in sa.SHIP.items():
        assert [o for _, o in sa.unit_layers(code)] == [sa.levels.LEVELS[code][lv] for lv in lvs]


@pytest.mark.skipif(not (DATA / "coverage/computed/osm-sa-study.json").is_file(), reason="no placewise-data")
def test_the_decision_recomputes_from_the_study():
    doc = json.loads((DATA / "coverage/computed/osm-sa-study.json").read_text(encoding="utf-8"))
    assert report.decided(doc) == {c: list(v) for c, v in sorted(sa.SHIP.items())}
    summary = report.decision_summary(doc)
    assert summary["countries"] == 13 and len(summary["assets"]) <= 13


def _members():
    from packbuild.admin2 import units
    from packbuild.osm.study import features

    out = []
    for code, levels in (("AL", (2, 3)), ("XK", (2,))):
        m = {}
        for i, lv in enumerate(levels):
            names = {"en": f"{code}{lv}", "und": f"{code}-{lv}"}
            u = units.Unit(f"osm:r{ord(code[0])}{lv}", names, None, code)
            rec = {"source": "openstreetmap", "file": "alb/a.osm.pbf", "sha256": "x", "parts": [code]}
            c = units.Country(code, code + "X", units.OSM, "openstreetmap", [u], [rec])
            m[lv] = (c, features([(_square(i, 0), u.id)]))
        out.append(m)
    return out


def test_a_pack_holds_admin_layers_and_odbl_notices(tmp_path):
    layers, specs = sa.pack_layers(_members())
    assert [layer.name for layer in layers] == ["admin2", "admin3"]
    assert [s.kind for s in specs] == ["admin2", "admin3"]
    assert layers[0].columns["country"] == ["AL", "XK"] and layers[1].columns["country"] == ["AL"]
    assert layers[0].sources == ("openstreetmap",)
    path = sa.write(tmp_path, "world-country-sa", "2026.12", _members())
    manifest = json.loads((path / "pack.json").read_text(encoding="utf-8"))
    assert manifest["sources"] == ["openstreetmap"]
    assert manifest["licence"] == "ODbL-1.0" and manifest["share_alike"] is True
    assert manifest["attribution"] == "© OpenStreetMap contributors"
    assert manifest["covers"] == ["AL", "XK"] and manifest["requires"] == ["world"]
    assert manifest["fallback"] == []
    release_checks.check_share_alike(path, manifest, load_sources())  # passes
    assert open_pack(path)["admin3"].count == 1


def test_the_release_refuses_a_share_alike_pack_without_notices_or_with_other_data(tmp_path):
    known = load_sources()
    good = {
        "name": "x-sa",
        "sources": ["openstreetmap"],
        **{k: "v" for k in release_checks.SHARE_ALIKE_NOTICES},
    }
    release_checks.check_share_alike(tmp_path, good, known)
    with pytest.raises(ValueError, match="share-alike data only"):
        release_checks.check_share_alike(
            tmp_path, {**good, "sources": ["openstreetmap", "naturalearth"]}, known
        )
    with pytest.raises(ValueError, match="lacks licence"):
        release_checks.check_share_alike(tmp_path, {**good, "licence": ""}, known)
    with pytest.raises(ValueError, match="fallback"):
        release_checks.check_share_alike(tmp_path, {**good, "fallback": ["world"]}, known)
    notes = release_notes.share_alike_notes(
        ["world", "x-sa"], {"world": {}, "x-sa": {**good, "share_alike": True}}
    )
    assert "Share-alike packs** (x-sa)" in "".join(notes) and "data.share_alike = true" in "".join(notes)
