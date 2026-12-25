"""packbuild coverage end to end: the GHS-POP grid summed into blocks (packbuild.coverage.grid), and
the report on a synthetic population grid, world pack and country pack, with known answers."""

import json
import zipfile

import numpy as np
import pytest
from ghsl_kit import write_tiff

from packbuild import languages
from packbuild.coverage import __main__ as cli
from packbuild.coverage import grid, layers, report
from packbuild.coverage.compute import Coverage
from packbuild.projection import WORLD_MOLLWEIDE
from packbuild.sources.ghsl.geotiff import GeoTiff
from placewise.model import Feature, Outline
from placewise.packs import LayerData, open_pack, write_pack

N = -200.0  # GHS-POP's no-data: sea
# 1 km cells, top-left corner (-1000, 3000) m (as tests/packbuild/test_towns_build.py)
PEOPLE = np.array([
    [10, 10, 0, 0, 0, 5],
    [10, 10, 0, 0, 0, 5],
    [0, 0, 0, 0, 0, 0],
    [40, 0, 20, N, N, N],
])  # fmt: skip


def lonlat(x, y):
    lon, lat = WORLD_MOLLWEIDE.inverse(x, y)
    return float(lat), float(lon)


def centre(row, col):
    return lonlat(-1000 + (col + 0.5) * 1000, 3000 - (row + 0.5) * 1000)


def box(south, west, north, east):
    return Feature((Outline((((south, west), (south, east), (north, east), (north, west)),)),))


def tif_bytes(array=PEOPLE, **kw):
    return write_tiff(np.asarray(array, dtype=np.float64), tile=(4, 2), compression=5, **kw)


# --- the grid ---


def test_blocks_of_one_keep_every_land_cell():
    tif = GeoTiff(tif_bytes())
    cells = list(grid.blocks(tif, 1))
    lat = np.concatenate([c.lat for c in cells])
    people = np.concatenate([c.population for c in cells])
    area = np.concatenate([c.area for c in cells])
    assert len(lat) == 21  # 24 cells, 3 of sea
    assert people.sum() == 110 and area.sum() == 21
    assert lat[0] == pytest.approx(centre(0, 0)[0])


@pytest.mark.parametrize("block", [2, 3, 5])
def test_blocks_keep_the_totals_whatever_their_size_and_the_bands(block):
    tif = GeoTiff(tif_bytes())  # bands of 2 rows; blocks of 3 straddle them
    cells = list(grid.blocks(tif, block))
    assert sum(c.population.sum() for c in cells) == 110
    assert sum(c.area.sum() for c in cells) == 21


def test_a_block_sits_at_its_centre_and_needs_a_land_cell():
    tif = GeoTiff(tif_bytes())
    cells = list(grid.blocks(tif, 2))
    lat = np.concatenate([c.lat for c in cells])
    lon = np.concatenate([c.lon for c in cells])
    people = np.concatenate([c.population for c in cells])
    area = np.concatenate([c.area for c in cells])
    assert len(lat) == 6  # 2 x 3 blocks, each with some land
    expect = lonlat(-1000 + 1000, 3000 - 1000)  # the top-left block's centre: a cell corner
    assert (lat[0], lon[0]) == pytest.approx(expect)
    assert people.tolist() == [40, 0, 10, 40, 20, 0] and area.tolist() == [4, 4, 4, 4, 3, 2]


def test_only_a_mollweide_grid_is_read(tmp_path):
    path = tmp_path / "pop.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("GHS_POP.tif", tif_bytes(citation="WGS 84"))
    with pytest.raises(ValueError, match="Mollweide"):
        grid.open_grid(path)


# the language policy of the synthetic world: XA's own language is "xx"; the US's English and Spanish
POLICY_WORLD = {
    "schema": 1,
    "sources": {"test": {"title": "test", "url": "https://example.org"}},
    "tags": {"xx": "Xx", "en": "English", "es": "Spanish"},
    "countries": {
        "XA": {"languages": ["xx"], "sources": ["test"]},
        "US": {"languages": ["en", "es"], "sources": ["test"]},
    },
    "areas": {},
}
POLICY = languages.Policy(POLICY_WORLD)


# --- the report ---


def write_packs(out, views=None, states=False):
    """A world pack with countries XA (rows 0-1) and US (rows 2-3), admin1 over XA's left half; a
    `usa` pack whose counties cover the US's left two columns (one county named, one not)."""
    split = centre(2, 0)[0] + 0.004  # between rows 1 and 2
    left, mid = centre(0, 1)[1] + 0.004, centre(0, 2)[1] + 0.004  # right of columns 1 and 2
    countries = LayerData(
        "countries", "polygon",
        {"id": ["iso:XA", "iso:US"], "name": ["Alphaland", "United States"], "iso2": ["XA", "US"],
         "iso3": ["XAA", "USA"], "adm0_a3": ["XAA", "USA"], **(views or {})},
        ("synthetic",), features=[box(split, -0.1, 0.1, 0.1), box(-0.1, -0.1, split, 0.1)],
    )  # fmt: skip
    admin1 = LayerData(
        "admin1", "polygon",
        {"id": ["iso:XA-01"], "name": ["One"], "country": ["XA"], "code": ["01"], "adm0_a3": ["XAA"]},
        ("synthetic",), features=[box(split, -0.1, 0.1, left)],
    )  # fmt: skip
    facts = LayerData(
        "country_facts", "point",
        {"id": ["XA", "US"], "name": ["Alphaland", "United States"], "iso2": ["XA", "US"],
         "languages": ["xx", "en-US,es-US"]},
        ("synthetic",), lat=np.zeros(2), lon=np.zeros(2),
    )  # fmt: skip
    world = write_pack(out, "world", "2026.11", [countries, admin1, facts], created="2026-11-18T00:00:00Z")
    counties = LayerData(
        "counties", "polygon",
        {"id": ["census:1", "census:2"], "name": ["West", ""], "state": ["ZZ", ""]},
        ("synthetic",), features=[box(-0.1, -0.1, split, left - 0.006), box(-0.1, left - 0.006, split, left)],
    )  # fmt: skip
    extra = []
    if states:  # Census-like states over the US's left two columns, and a territory over the rest
        extra.append(LayerData(
            "states", "polygon",
            {"id": ["iso:US-ZZ", "iso:US-PR"], "name": ["Zedland", "Puerto Rico"], "usps": ["ZZ", "PR"]},
            ("synthetic",), features=[box(-0.1, -0.1, split, left), box(-0.1, left, split, 0.1)],
        ))  # fmt: skip
    usa = write_pack(out, "usa", "2026.11", [counties, *extra], created="2026-11-18T00:00:00Z")
    assert mid > left
    return open_pack(world), open_pack(usa)


def test_the_report_on_a_synthetic_world(tmp_path):
    world, usa = write_packs(tmp_path / "packs")
    cov = Coverage([world, usa], policy=POLICY).run(grid.blocks(GeoTiff(tif_bytes()), 1))
    doc = report.document(cov, "2026.11", {}, 1, "test")
    countries = doc["worldviews"]["de_facto"]["countries"]
    xa, us = countries["XA"], countries["US"]
    assert (xa["population"], xa["land_km2"]) == (50, 12)  # rows 0-1
    assert (us["population"], us["land_km2"]) == (60, 9)  # rows 2-3 less the sea
    # admin1 is the engine's answer: its polygon covers XA's left two columns only, but the engine
    # names the country's nearest admin1 within 12 nmi on land too, so all of XA is covered; a
    # country with no admin1 of its own borrows a neighbour's, which covers nothing of it
    assert xa["population_share"]["admin1:*"] == 1
    assert xa["area_share"]["land"]["admin1:*"] == 1
    assert us["population_share"]["admin1:*"] == 0  # the US has no admin1 feature
    assert xa["area_share"]["eez"] is None
    # counties cover the US's left two columns: 40 of 60 people (the named county holds them)
    assert us["population_share"]["admin2:*"] == pytest.approx(40 / 60, abs=1e-6)
    assert us["population_share"]["admin2:en"] == pytest.approx(40 / 60, abs=1e-6)
    assert us["area_share"]["land"]["admin2:*"] == pytest.approx(4 / 9, abs=1e-6)
    # English is a local language of the US (the language policy), not of XA
    assert us["population_share"]["admin2:local"] == pytest.approx(40 / 60, abs=1e-6)
    assert xa["population_share"]["admin1:local"] == 0
    assert doc["worldviews"]["de_facto"]["world"]["population_share"]["admin0:*"] == 1
    features = doc["features"]["usa/counties"]["attributes"]
    assert features["name:en"]["US"] == [2, 1, 0.5]
    assert features["admin1"]["*"] == [2, 1, 0.5]
    assert doc["keys"]["admin2:*"]["from"] == ["usa/counties"]
    md = report.markdown(doc)
    assert "| `admin2:*` | 36.4% |" in md  # 40 of the world's 110 people


def test_official_borders_count_the_people_they_answer_for_and_drawn_ones_never(tmp_path):
    world, _ = write_packs(tmp_path / "packs")
    split, left = centre(2, 0)[0] + 0.004, centre(0, 1)[1] + 0.004

    def pack(name, layer, **columns):
        n = len(columns["id"])
        columns = {"name": ["x"] * n, "country": ["XA"] * n, **columns}
        features = [box(split, -0.1, 0.1, left), box(split, left, 0.1, 0.1)][:n]
        data = LayerData(layer, "polygon", columns, ("synthetic",), features=features)
        path = write_pack(tmp_path / "packs", name, "2026.11", [data], created="2026-11-18T00:00:00Z")
        return open_pack(path)

    def share(*packs):
        cov = Coverage([world, *packs], policy=POLICY).run(grid.blocks(GeoTiff(tif_bytes()), 1))
        doc = report.document(cov, "2026.11", {}, 1, "test")
        found = doc["worldviews"]["de_facto"]["countries"]["XA"]["population_share"]
        return found.get("official_state:*"), found.get("official_town:*")

    # XA's left two columns hold 40 of its 50 people
    states = pack("xaa-states", "states", id=["iso:XA-01", "iso:XA-02"], method=["", "derived"])
    towns = pack("xaa-municipal", "admin3", id=["t:1", "t:2"], municipal=["1", ""])
    drawn = pack("xaa-drawn", "admin3", id=["d:1", "d:2"], municipal=["1", "1"], method=["derived"] * 2)
    assert share(states, towns) == (pytest.approx(0.8), pytest.approx(0.8))
    assert share(drawn) == (None, 0.0)
    assert share() == (None, None)


@pytest.mark.parametrize(("layer", "key"), [("metros", "metro"), ("regions", "region")])
def test_a_drawn_metro_or_region_never_counts_as_a_countrys_own(tmp_path, layer, key):
    world, _ = write_packs(tmp_path / "packs")
    split, left = centre(2, 0)[0] + 0.004, centre(0, 1)[1] + 0.004

    def share(name, method):
        columns = {"id": ["m:1", "m:2"], "name": ["x", "y"], "country": ["XA"] * 2, "method": method}
        features = [box(split, -0.1, 0.1, left), box(split, left, 0.1, 0.1)]
        data = LayerData(layer, "polygon", columns, ("synthetic",), features=features)
        path = write_pack(tmp_path / "packs", name, "2026.11", [data], created="2026-11-18T00:00:00Z")
        cov = Coverage([world, open_pack(path)], policy=POLICY).run(grid.blocks(GeoTiff(tif_bytes()), 1))
        doc = report.document(cov, "2026.11", {}, 1, "test")
        found = doc["worldviews"]["de_facto"]["countries"]["XA"]["population_share"]
        return found.get(f"{key}:*"), found.get(f"modelled_{key}:*")

    # the left outline holds 40 of XA's 50 people, the right one the others
    assert share("all-drawn", ["derived"] * 2) == (0.0, 1.0)
    assert share("left-listed", ["", "derived"]) == (pytest.approx(0.8), pytest.approx(0.2))
    assert share("all-listed", ["", ""]) == (1.0, None)


def test_local_follows_the_policy_of_the_features_admin1(tmp_path):
    """A region whose list differs from its country's: XA-01 uses English, the rest of XA doesn't."""
    world, usa = write_packs(tmp_path / "packs")
    sub = {"XA": {"schema": 1, "country": "XA", "sources": {}, "subdivisions": {
        "iso:XA-01": {"languages": ["en"], "sources": ["test"]}}}}  # fmt: skip
    cov = Coverage([world, usa], policy=languages.Policy(POLICY_WORLD, sub))
    cov.run(grid.blocks(GeoTiff(tif_bytes()), 1))
    doc = report.document(cov, "2026.11", {}, 1, "test")
    xa = doc["worldviews"]["de_facto"]["countries"]["XA"]
    assert xa["population_share"]["admin1:local"] == 1  # the engine names XA-01 all over XA
    assert doc["features"]["world/admin1"]["attributes"]["name:local"]["XA"] == [1, 1, 1.0]
    # the country itself is named in English, which is not XA's language
    assert xa["population_share"]["admin0:local"] == 0


@pytest.mark.parametrize(
    ("name", "region", "language"),
    [
        ("Montréal", "QC", "fr"),
        ("Trois-Rivières", "QC", "fr"),
        ("Québec", "QC", "fr"),
        ("Toronto", "ON", "en"),
    ],
)
def test_an_official_name_in_canada_is_local_whatever_its_region(name, region, language):
    """#33: StatCan's names were read as English, so Quebec's counted as no local name."""

    class Layer:
        name, count, fields = "csd", 2, {"name": "str"}

        def column(self, field):
            return [name, ""]

    policy = languages.Policy(
        {"schema": 1, "sources": {}, "countries": {"CA": {"languages": ["en", "fr"], "sources": ["t"]}}},
        {"CA": {"schema": 1, "country": "CA", "sources": {}, "subdivisions": {
            f"iso:CA-{region}": {"languages": [language], "sources": ["t"]}}}},
    )  # fmt: skip
    cov = Coverage.__new__(Coverage)
    cov.policy = policy
    place = (["CA", "CA"], [f"iso:CA-{region}"] * 2)
    got = cov.names_of(Layer(), layers.TABLE["can/csd"], *place)
    assert got["local"].tolist() == got["en"].tolist() == [True, False]
    elsewhere = cov.names_of(Layer(), layers.TABLE["can/csd"], ["JP", "JP"], [None, None])
    assert elsewhere["local"].tolist() == [False, False]


def test_matching_a_name_tag_to_a_local_tag():
    assert languages.matches("en", "en")
    assert languages.matches("zh", "zh-Hant-HK")  # a bare tag can't be told apart
    assert not languages.matches("zh-Hans", "zh-Hant-HK")
    assert not languages.matches("sr-Latn", "sr-Cyrl")
    assert languages.matches("zh-Hant", "zh-Hant-TW")
    assert not languages.matches("pt-BR", "pt-PT")
    assert not languages.matches("fr", "en")


def test_a_worldview_lists_only_the_countries_it_changes(tmp_path):
    # the "IN" view puts Alphaland's polygon in the US; "GB" changes nothing
    world, usa = write_packs(tmp_path / "packs", {"adm0_a3_in": ["USA", "USA"], "adm0_a3_gb": ["XAA", "USA"]})
    cov = Coverage([world, usa], policy=POLICY).run(grid.blocks(GeoTiff(tif_bytes()), 1))
    doc = report.document(cov, "2026.11", {}, 1, "test")
    assert set(doc["worldviews"]) == {"de_facto", "GB", "IN"}
    assert doc["worldviews"]["GB"]["countries"] == {}
    india = doc["worldviews"]["IN"]["countries"]
    assert india["XA"] is None
    assert (india["US"]["population"], india["US"]["land_km2"]) == (110, 21)
    # the counties hold 40 of the view's 110 US people
    assert india["US"]["population_share"]["admin2:*"] == pytest.approx(40 / 110, abs=1e-6)
    rows = report.manual_rows(doc)
    assert [r["worldview"] for r in rows if r["country"] == "US" and r["layer"] == "admin"].count("IN") == 1


def test_reference_agreement_against_a_country_pack(tmp_path):
    world, usa = write_packs(tmp_path / "packs", states=True)
    cov = Coverage([world, usa], policy=POLICY).run(grid.blocks(GeoTiff(tif_bytes()), 1))
    refs = {r["name"]: r for r in report.document(cov, "2026.11", {}, 1, "test")["references"]}
    # the states answer 4 cells (the territory is left out); the engine reports them all in the US
    border = refs["US border: Natural Earth countries vs Census states"]
    assert (border["cells"], border["population"], border["cell_share"]) == (4, 1, 1)
    # the world admin1 has nothing in the US (the engine borrows XA's there): no agreement
    assert refs["US states: Natural Earth admin1 vs Census states"]["population"] == 0
    assert "Canada border: Natural Earth countries vs StatCan provinces" not in refs  # no such layer


def test_reference_keys_compare_like_with_like():
    assert layers.admin1_key("iso:IN-OR") == "IN-OD" and layers.admin1_key("iso:US-CA") == "US-CA"
    border = next(r for r in layers.REFERENCES if r.layer == "usa/states" and r.subject == "country")
    assert border.key({"usps": "PR", "id": "iso:US-PR"}) is None
    assert border.key({"usps": "CA", "id": "iso:US-CA"}) == "US"


def test_the_manual_matrix_covers_every_country_and_keeps_reviewed_rows(tmp_path):
    world, usa = write_packs(tmp_path / "packs")
    cov = Coverage([world, usa], policy=POLICY).run(grid.blocks(GeoTiff(tif_bytes()), 1))
    doc = report.document(cov, "2026.11", {}, 1, "test")
    rows = report.manual_rows(doc)
    from placewise.constants.countries.countries import BY_ALPHA2

    assert {r["country"] for r in rows} == set(BY_ALPHA2)
    assert len(rows) == len(BY_ALPHA2) * len(report.MANUAL_LAYERS) * len(report.MANUAL_LANGUAGES)
    us2 = next(
        r for r in rows if (r["country"], r["layer"], r["level"], r["language"]) == ("US", "admin", 2, "en")
    )
    assert (us2["status"], us2["source"], us2["review"]) == ("partial", "usa/counties", report.SEEDED)
    fr = next(
        r for r in rows if (r["country"], r["layer"], r["level"], r["language"]) == ("FR", "admin", 2, "en")
    )
    assert fr["status"] == "none" and fr["source"] == ""
    reviewed = {**us2, "status": "verified", "notes": "checked by hand", "review": "2026-12-15 maintainer"}
    again = report.read_manual(report.write_manual(report.manual_rows(doc, [reviewed])))
    kept = next(
        r
        for r in again
        if (r["country"], r["layer"], r["level"], r["language"]) == ("US", "admin", "2", "en")
    )
    assert (kept["status"], kept["notes"]) == ("verified", "checked by hand")


def test_the_command_writes_the_report_into_placewise_data(tmp_path):
    world, usa = write_packs(tmp_path / "packs")
    pop = tmp_path / "pop.zip"
    with zipfile.ZipFile(pop, "w") as z:
        z.writestr("GHS_POP.tif", tif_bytes())
    data = tmp_path / "placewise-data"
    folder = data / "datasets" / "languages"
    folder.mkdir(parents=True)
    (folder / "world.json").write_text(json.dumps(POLICY_WORLD), encoding="utf-8")
    assert cli.main([str(world.path), str(usa.path), "--data", str(data), "--population", str(pop),
                     "--block", "1", "--seed-manual"]) == 0  # fmt: skip
    doc = json.loads((data / "coverage" / "computed" / "2026.11.json").read_text())
    assert doc["inputs"]["population"]["file"] == "pop.zip" and doc["grid"]["population"] == 110
    assert doc["inputs"]["population"]["licence"] == "CC-BY-4.0"
    assert doc["inputs"]["languages"]["sha256"] == languages.digest(folder)
    md = (data / "coverage" / "computed" / "2026.11.md").read_text()
    assert "GHS-POP R2023A" in md and "Changes: summed into square blocks" in md  # CC BY 4.0's notice
    assert (data / "coverage" / "manual.csv").read_text().startswith(",".join(report.MANUAL_FIELDS))
