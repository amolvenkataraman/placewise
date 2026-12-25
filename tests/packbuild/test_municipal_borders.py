"""packbuild.municipal_borders end to end on a made-up country (municipal_kit): borders stay shared,
units find their towns, and a pack comes out the same twice."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from municipal_kit import NATIVE, UNITS, geojson, known, record, square, world

from packbuild.municipal_borders import build, flag
from packbuild.municipal_borders import record as rec
from packbuild.municipal_borders.measure import agree, suggest
from packbuild.municipal_borders.naming import city_units, link, towns
from packbuild.municipal_borders.naming.names import Cleaner, bare, key, similarity, unlike, without
from packbuild.municipal_borders.read import files, geometry, units
from placewise.packs import open_pack


@pytest.fixture
def country(tmp_path):
    """(record, cache folder, packs folder) with the units' file already in the cache."""
    pytest.importorskip("pyogrio")
    pytest.importorskip("pyproj")
    cache = tmp_path / "cache"
    (cache / "files").mkdir(parents=True)
    raw = cache / "files" / "raw.geojson"
    sha, size = geojson(raw)
    raw.rename(cache / "files" / f"{sha[:16]}.geojson")
    doc = record()
    doc["layers"]["admin3"] |= {"sha256": sha, "size": size}
    packs = tmp_path / "packs"
    packs.mkdir()
    return doc, cache, world(packs)


def linked(country):
    doc, cache, packs = country
    level = units.load(doc, "admin3", cache, packs)
    return level, link.link(level, known(), doc)


# --- names


def test_clean_names():
    clean = Cleaner({"strip_prefix": ["Kota "], "strip_suffix": [" City"], "replace": [[r" \(.*\)$", ""]]})
    assert clean("Kota Bandung") == "Bandung"
    assert clean("Cebu City (Capital)") == "Cebu"
    assert clean("Kota ") == "Kota"  # nothing left: as it was
    assert Cleaner({"title_case": True})("SAN JUAN DE LA MAR") == "San Juan de la Mar"
    assert Cleaner({})("Deri\u0307k") == "Derik"  # Türkiye's file decomposes the dotted i


def test_words_that_make_no_difference():
    assert without({"bacoorcity"}, ["city"]) == {"bacoorcity", "bacoor"}
    assert without({"city", "ab"}, ["city"]) == {"city", "ab"}


def test_names_compare_whatever_their_spelling():
    assert key("Şanlıurfa") == key("SANLIURFA")
    assert key("Sto. Tomas") == key("Santo Tomás")
    assert similarity(key("Banjar Baru"), key("Banjarbaru")) == 1.0
    assert similarity("ica", "ilo") == 0.0


# --- outlines


def shapes():
    return [([[np.array(square(w, s))]], ident) for ident, _, _, _, w, s in UNITS]


def test_neighbours_keep_one_border():
    pytest.importorskip("shapely")
    feats = geometry.features(shapes(), 25.0)
    corners = [set(f.outlines[0].rings[0]) for f in feats]
    assert all(4 <= len(c) < 200 for c in corners)  # of 800
    assert len(corners[0] & corners[1]) >= 2
    s = geometry.slivers(feats)
    assert s.overlap_km2 == pytest.approx(0, abs=1e-6)
    assert s.gap_km2 == pytest.approx(0, abs=1e-6)


def test_slivers_are_measured():
    pytest.importorskip("shapely")
    moved = shapes()
    moved[1][0][0][0] = moved[1][0][0][0] - [0.0001, 0]  # 11 m into its neighbour, over 111 km
    assert geometry.slivers(geometry.features(moved, 0)).overlap_km2 == pytest.approx(1.2, abs=0.3)


def test_a_unit_smaller_than_the_tolerance_keeps_three_corners():
    tiny = np.array([[0, 0], [1e-5, 0], [1e-5, 1e-5], [0, 1e-5], [0, 0]])
    (f,) = geometry.features([([[tiny]], "a")], 25.0)
    assert len(f.outlines[0].rings[0]) == 3


# --- units and links


def test_units_find_their_towns(country):
    level, links = linked(country)
    by_id = {u.id: u for u in level.units}
    assert by_id["codab:X001"].geonames == "geonames:1"  # the seat, though the other Alpha is bigger
    assert by_id["codab:X002"].geonames == "geonames:3"  # by its cleaned name
    assert by_id["codab:X003"].geonames == "geonames:4"  # not the part of town of that name
    assert by_id["codab:X003"].name == "San José"
    assert by_id["codab:X003"].published == ("San Jose",)
    assert not by_id["codab:X004"].municipal
    assert {i: u.city_geonames for i, u in by_id.items()} == {
        "codab:X001": "geonames:1", "codab:X002": "geonames:1", "codab:X003": "", "codab:X004": "",
    }  # fmt: skip
    assert links.problems == []
    assert [level.units[k].id for k, _, _ in links.ambiguous] == ["codab:X001", "codab:X003"]


def test_the_record_decides_links(country):
    doc, *rest = country
    doc["links"] = {"codab:X001": "geonames:2", "codab:X002": "", "codab:X009": "geonames:3"}
    level, links = linked((doc, *rest))
    assert [u.geonames for u in level.units[:2]] == ["geonames:2", ""]
    assert links.problems == ["links: no unit codab:X009"]


def test_a_name_that_says_what_the_place_is_is_unlike_the_towns():
    assert unlike("Municipio de Azua", ["Azua"])
    assert unlike("সাভার উপজেলা", ["Savar"])  # Savar Upazila; the source has English names only
    assert unlike("تحصیل مری", ["Murree"])
    assert not unlike("সিলেট", ["Sylhet"])


def test_a_town_is_shown_by_the_nearest_tag_as_the_engine_does():
    """GeoNames calls Pucón "Buscarlo" in es-CL, which Chile's `es` finds."""
    assert towns.resolve({"en": "Pucón", "es-CL": "Buscarlo"}, "es") == "Buscarlo"
    assert towns.resolve({"es": "Pucón", "es-CL": "Buscarlo"}, "es") == "Pucón"
    assert towns.resolve({"zh": "普孔"}, "zh-Hant") == "普孔"
    assert towns.resolve({"en": "Pucón"}, "es") is None


def test_a_unit_with_another_units_name_is_listed_and_put_right(country):
    """Chile's file calls two comunas Tocopilla; one of them is Pozo Almonte."""
    doc, *rest = country
    doc["clean"]["names"] = {"codab:X002": "Alpha"}
    level, _ = linked((doc, *rest))
    assert agree.shared_names(level) == {"Alpha": 2}
    doc["clean"]["names"] = {"codab:X001": "Omega"}
    level, _ = linked((doc, *rest))
    assert agree.shared_names(level) == {}
    assert (level.units[0].name, level.units[0].published) == ("Omega", ())  # the wrong one is no alias


def test_only_units_that_are_one_town(country):
    doc, *rest = country
    doc["rollups"], doc["links"] = [], {}
    level, _ = linked((doc, *rest))
    towns_known, inside = known(), level.locate(known().lat, known().lon)
    whole = np.array([kind != towns.SECTION for kind in towns_known.kind])  # San José is a part of a town
    alone = [
        {towns_known.ids[t] for t in np.flatnonzero((inside == k) & whole)} == {u.geonames}
        for k, u in enumerate(level.units)
    ]
    assert 0 < sum(alone) < len(alone)  # the made-up country has both kinds
    doc["filter"] = {"one_town": {"why": "a kommun holds several towns"}}
    level, _ = linked((doc, *rest))
    assert [u.municipal for u in level.units] == alone


def test_a_rollup_leaves_towns_in_their_own_right(country):
    doc, *rest = country
    doc["links"] = {"codab:X002": ""}
    doc["rollups"][0]["unlinked"] = True
    level, _ = linked((doc, *rest))
    assert [u.city_geonames for u in level.units[:2]] == ["geonames:1", "geonames:1"]
    doc["links"] = {}  # X002 is a town of GeoNames now
    level, _ = linked((doc, *rest))
    assert [u.city_geonames for u in level.units[:2]] == ["geonames:1", ""]
    del doc["rollups"][0]["unlinked"]
    doc["rollups"][0]["except"] = ["codab:X001"]
    level, _ = linked((doc, *rest))
    assert [u.city_geonames for u in level.units[:2]] == ["", "geonames:1"]


def test_a_rollup_without_its_city_is_a_problem(country):
    doc, *rest = country
    doc["rollups"][0]["matches"] = "^(Gamma)$"
    _, links = linked((doc, *rest))
    assert links.problems == ["rollups: Gamma: no such town"]


def test_agreement_and_suggestions(country, monkeypatch):
    monkeypatch.setattr(suggest, "WITHIN_KM", 200.0)  # the kit's units are a degree wide
    doc, *rest = country
    doc["rollups"] = []
    level, _ = linked((doc, *rest))
    lat, lon = np.full(40, -0.5), np.array([-0.5] * 20 + [0.5] * 20)
    written = agree.Written(["Alpha"] * 20 + ["Alpha"] * 15 + ["Beta"] * 5, {})
    a = agree.places(level, known(), written, lat, lon, np.ones(40), 1.0)
    assert (a.share["right"], a.share["other"]) == (0.625, 0.375)
    assert a.worst[0][:4] == (15, "Beta", "Alpha", "other")
    ((city, found),), seats = suggest.find(level, known(), written, lat, lon)
    assert (city, seats) == (1, [])  # the biggest Alpha
    assert found == [(1, 20, 0.25, 0.75)]


def test_suggestions_go_into_the_record_and_leave_it_sound():
    found = {
        "suggested_spelling": {"Kadiköy": "Kadıköy", "Alpha": "Alfa"},
        "suggested_links": {"codab:X001": ["geonames:2", "Alpha", "Alpha", 9, 0.0, 1.0]},
        "suggested_rollups": [
            {"city": "geonames:1", "where": {"column": "code", "in": ["X002"]}, "why": "written so"}
        ],
    }
    doc = record(clean={"spelling": {"Alpha": "ALPHA"}}, links={"codab:X001": ""}, rollups=[])
    doc = suggest.apply(doc, found)
    assert doc["clean"]["spelling"] == {"Alpha": "ALPHA", "Kadiköy": "Kadıköy"}  # the record's own stay
    assert doc["links"] == {"codab:X001": ""}
    assert [r["city"] for r in doc["rollups"]] == ["geonames:1"]
    assert rec.problems(doc) == []


def test_a_unit_named_by_an_adjective_of_its_town():
    assert link._starts(key("Yalta"), key("Yaltynska"), 4)
    assert not link._starts(key("Sumy"), key("Sambirska"), 4)


def test_weights_share_a_squares_people(monkeypatch):
    class Cells:
        lat, lon, people = np.array([0.01, 5.0]), np.array([0.01, 5.0]), np.array([90.0, 10.0])

    at = np.array([0.02, 0.03, 40.0]), np.array([0.02, 0.03, 0.0])
    monkeypatch.setattr(agree, "MOST", 1.0)
    w, covered = agree.weights(Cells, *at)
    assert (w.tolist(), covered) == ([45.0, 45.0, 0.0], 0.9)
    monkeypatch.setattr(agree, "MOST", 0.1)
    assert agree.weights(Cells, *at)[0].tolist() == [10.0, 10.0, 0.0]  # none stands for too many


# --- packs


def test_build_is_the_same_twice_and_answers(country, tmp_path):
    doc, cache, packs = country
    (one,) = build.run([doc], tmp_path / "a", cache, packs)
    (two,) = build.run([doc], tmp_path / "b", cache, packs)
    assert one.name == "idn-municipal-2026.12.2.pw"
    assert one.read_bytes() == two.read_bytes()
    pack = open_pack(one)
    layer = pack["admin3"]
    row = {i: k for k, i in enumerate(layer.column("id").tolist())}["codab:X002"]
    got = {
        f: str(layer.column(f)[row]) for f in ("name", "municipal", "geonames", "city_geonames", "aliases")
    }
    assert got == {
        "name": "Beta", "municipal": "1", "geonames": "geonames:3", "city_geonames": "geonames:1",
        "aliases": "Beta Lama",
    }  # fmt: skip
    assert pack.manifest["municipal"]["ID"]["known_limits"] == ["made up"]
    assert pack.manifest["covers"] == ["ID"]


def test_a_published_layer_is_marked_not_copied(country, tmp_path):
    doc, cache, packs = country
    (own,) = build.run([doc], tmp_path / "a", cache, packs)
    published = packs / "idn-2026.12.pw"
    published.write_bytes(own.read_bytes())
    again = record(rollups=[], filter={}, clean={}, links={"codab:X004": "geonames:5"})
    again["layers"]["admin3"] = {"format": "pack", "pack": "idn", "layer": "admin3"}
    (marked,) = build.run([again], tmp_path / "b", cache, packs)
    before, after = open_pack(published)["admin3"], open_pack(marked)["admin3"]
    assert before.column("id").tolist() == after.column("id").tolist()
    assert [before.feature(r).outlines for r in range(4)] == [after.feature(r).outlines for r in range(4)]
    rows = {i: k for k, i in enumerate(after.column("id").tolist())}
    assert str(after.column("geonames")[rows["codab:X004"]]) == "geonames:5"
    assert str(after.column("municipal")[rows["codab:X004"]]) == "1"
    assert set(after.fields) >= set(flag.ENGINE_KEYS)


def test_what_the_writer_makes_itself_is_not_copied():
    names = ["manifest", "admin2/edges/x", "dict/rows-u4", "dict/strings", "admin2/id"]
    assert [n for n in names if flag._copied(n)] == ["admin2/id"]


def test_a_refused_record_builds_nothing(country, tmp_path):
    doc, cache, packs = country
    with pytest.raises(rec.RecordError, match="refused"):
        build.run([doc | {"status": "refused"}], tmp_path, cache, packs)


def test_changed_bytes_are_refused(country, monkeypatch):
    doc, cache, _ = country
    layer = doc["layers"]["admin3"] | {"sha256": "1" * 64}
    source = next((cache / "files").iterdir())
    monkeypatch.setattr(files.urllib.request, "urlopen", lambda *a, **k: source.open("rb"))
    with pytest.raises(rec.RecordError, match="the publisher changed it"):
        files.local(layer, cache)
    assert len(list((cache / "files").iterdir())) == 1


def test_geoparquet(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pytest.importorskip("shapely")
    import pyarrow.parquet as pq
    import shapely

    shape = shapely.to_wkb(shapely.Polygon(square(0, 0)))
    table = pa.table({"code": ["a", "b"], "geometry": pa.array([shape, None], pa.binary())})
    meta = b'{"primary_column": "geometry", "columns": {"geometry": {"encoding": "WKB"}}}'
    pq.write_table(table.replace_schema_metadata({b"geo": meta}), tmp_path / "a.parquet")
    got = files.geoparquet(tmp_path / "a.parquet", ["code"])
    assert (got.columns, [len(p) for p in got.polys]) == ({"code": ["a", "b"]}, [1, 0])
    assert got.polys[0][0][0].tolist() == square(0, 0)
    with pytest.raises(rec.RecordError, match="no column nope"):
        files.geoparquet(tmp_path / "a.parquet", ["nope"])


def test_towns_have_the_names_only_the_names_table_gives(tmp_path):
    found = towns.load(world(tmp_path) / "world-2026.12.pw", "ID")
    for ident, name in NATIVE.items():
        assert found.shown[found.index()[f"geonames:{ident}"]] != name  # not the country's language
        assert key(name) in found.keys[found.index()[f"geonames:{ident}"]]


def test_a_town_shown_under_another_places_name_is_listed(country):
    level, links = linked(country)
    towns_ = known()
    towns_.shown = list(towns_.name)
    assert link.misnamed(links, level, towns_) == ([], [])
    k = next(k for k, u in enumerate(level.units) if u.geonames)
    t = towns_.index()[level.units[k].geonames]
    towns_.shown[t] = "san borja"
    assert link.misnamed(links, level, towns_)[0] == [(k, "san borja", level.units[k].name, t)]
    name = level.units[k].name
    towns_.shown[t], towns_.english = f"{name} City", [""] * len(towns_)
    assert link.misnamed(links, level, towns_) == ([], [])
    assert link.respelled(level, towns_) == [(k, f"{name} City", t)]
    towns_.english[t] = f"{name} district"
    assert link.misnamed(links, level, towns_)[0] == [(k, f"{name} district", name, t)]


def test_misnamed_towns_are_left_unlinked_when_the_record_says_so(country):
    doc, cache, packs = country
    doc["clean"] = {**doc.get("clean", {}), "unlink_misnamed": True}
    level, towns_ = units.load(doc, "admin3", cache, packs), known()
    towns_.shown = ["san borja (elsewhere)"] * len(towns_)
    links = link.link(level, towns_, doc)
    assert links.dropped and all(links.how[k] == "record" for k, u in enumerate(level.units) if u.geonames)
    doc["clean"]["town_names"] = True  # then a label is no reason: the unit's own name is shown
    towns_.shown = [f"{name} district" for name in towns_.name]
    assert not link.link(units.load(doc, "admin3", cache, packs), towns_, doc).dropped


def test_units_answer_with_their_name_in_each_language(country, tmp_path):
    doc, cache, packs = country
    (path,) = build.run([doc], tmp_path, cache, packs)
    core = open_pack(path)["admin3"]._core
    meta = json.loads(core.pack.manifest)["names"]
    assert meta["layers"] == {"admin3": {"entries": len(UNITS)}} and meta["policy"] == {"ID": ["id"]}
    assert len(core.array("admin3/names/start")) == len(UNITS) + 1


def test_a_city_that_is_another_layers_unit(country):
    doc, cache, packs = country
    doc["links"], doc["clean"] = {}, {**doc.get("clean", {}), "town_names": True}
    doc["rollups"] = [{"unit": {"pack": "idn", "layer": "admin2"}, "name": "prov_name", "why": "its part"}]
    level = units.load(doc, "admin3", cache, packs)
    link.link(level, known(), doc)
    assert all(u.town_names == bool(u.geonames) for u in level.units)
    column = {"id": ["idn:1", "idn:2"], "name": ["Kota Alpha", "Delta"]}
    pack = SimpleNamespace(column=column.get)
    level.units[1].city_geonames = "geonames:1"  # has a city already
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(city_units.files, "pack_rows", lambda *_: (pack, np.arange(2)))
        problems = city_units.fill(level, doc, packs)
    assert [u.city_unit for u in level.units] == ["idn:1", "", "", ""]
    assert problems == ["rollups: 0 units of idn are named Gamma"]


def test_a_name_without_its_accents_is_left_out():
    assert bare("Cesme", "Çeşme") and bare("Kadikoy", "Kadıköy")
    assert not any(bare(n, "Çeşme") for n in ("Çeşme", "Chesme"))
    assert not bare("Buca", "Buca") and not bare("BUCA", "Buca")
    spec = {"names": [{"column": "tr", "tag": "tr"}, {"column": "en", "tag": "en"}]}
    row = {"tr": "Selçuk", "en": "Selcuk"}
    unit = units._unit("x:1", spec, row, Cleaner({}), {}, "tr")
    assert (unit.names, unit.bare, unit.published) == ({"tr": "Selçuk"}, ("en",), ("Selcuk",))
    town = known()
    town.english = [f"{n} district" for n in town.name]
    unit.geonames = town.ids[0]
    link.show_own(unit, town, town.index())
    assert unit.town_names and unit.names["en"] == "Selçuk"
    unit = units._unit("x:1", spec, row, Cleaner({}), {}, "tr")
    town.english, unit.geonames = list(town.name), town.ids[0]
    link.show_own(unit, town, town.index())
    assert "en" not in unit.names


def test_unlike_compares_names_of_one_script():
    assert unlike("san borja", ["Miraflores"])
    assert not unlike("Mueang Nakhon Pathom", ["Nakhon Pathom"])
    assert unlike("กรุงเทพ", ["Bangkok"]) is None
    assert unlike("Kemer (lungsod)", ["Kemer"]) and not unlike("Kemer (Antalya)", ["Kemer (Antalya)"])


def test_a_towns_own_name_beats_an_old_one_across_the_border(country):
    doc, cache, packs = country
    level = units.load(doc, "admin3", cache, packs)
    point = np.array([-0.5]), np.array([0.01])  # in Beta Lama, a kilometre from Alpha
    city = towns.Towns(["geonames:9"], ["Alpha"], *point, ["PPLA"], np.array([9]), [{"alpha", "betalama"}])
    link.link(level, city, {**doc, "links": {}, "rollups": []})
    assert {u.name: u.geonames for u in level.units if u.geonames} == {"Alpha": "geonames:9"}
