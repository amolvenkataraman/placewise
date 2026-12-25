"""packbuild.municipal_borders.read.files: a GeoPackage in a zip, on a national grid, as Germany's
and Switzerland's surveys publish theirs."""

import hashlib
import io
import json
import zipfile

import numpy as np
import pytest
from municipal_country_kit import UNITS, geojson, record

from packbuild.municipal_borders import record as rec
from packbuild.municipal_borders.naming.names import Cleaner
from packbuild.municipal_borders.read import files, units

MEMBER = "borders/units.gpkg"


@pytest.fixture
def zipped(tmp_path):
    """(the record's layer, cache folder) of the kit's units in UTM zone 31N, zipped."""
    pyogrio = pytest.importorskip("pyogrio")
    pyproj = pytest.importorskip("pyproj")
    geojson(tmp_path / "units.geojson")
    _, _, wkb, values = pyogrio.raw.read(tmp_path / "units.geojson", columns=["code", "name"])
    to_grid = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:32631", always_xy=True)
    moved = []
    for blob in wkb:  # one ring: byte order, type, 1, the count, then the vertices
        xy = np.frombuffer(blob, "<f8", offset=13).reshape(-1, 2)
        moved.append(blob[:13] + np.column_stack(to_grid.transform(*xy.T)).astype("<f8").tobytes())
    pyogrio.raw.write(
        tmp_path / "units.gpkg", np.array(moved, dtype=object), values, ["code", "name"],
        geometry_type="Polygon", crs="EPSG:32631", layer="units",
    )  # fmt: skip
    cache = tmp_path / "cache"
    (cache / "files").mkdir(parents=True)
    raw = cache / "files" / "raw.zip"
    with zipfile.ZipFile(raw, "w") as z:
        z.write(tmp_path / "units.gpkg", MEMBER)
    data = raw.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    raw.rename(raw.with_name(f"{sha[:16]}.zip"))
    layer = record()["layers"]["admin3"]
    layer |= {"format": "geopackage", "layer": "units", "member": MEMBER, "sha256": sha, "size": len(data)}
    layer["url"] = "https://example.com/units.zip"
    return layer, cache


def test_a_geopackage_in_a_zip_on_a_national_grid(zipped):
    layer, cache = zipped
    for _ in range(2):  # taken out of the zip once, then read again
        table = files.read(layer, cache, ["code", "name"])
        assert table.columns["code"] == [u[0] for u in UNITS]
        for polys, (*_, west, south) in zip(table.polys, UNITS, strict=True):
            ring = polys[0][0]
            assert np.allclose(ring.min(axis=0), (west, south), atol=1e-4)
            assert np.allclose(ring.max(axis=0), (west + 1, south + 1), atol=1e-4)
    assert len(list((cache / "files").iterdir())) == 2


def test_a_member_the_zip_lacks(zipped):
    layer, cache = zipped
    with pytest.raises(rec.RecordError, match="no member other"):
        files.read(layer | {"member": "other.gpkg"}, cache, ["code"])


def test_only_a_geopackage_has_a_member():
    doc = record()
    doc["layers"]["admin3"]["member"] = MEMBER
    assert any("member" in p for p in rec.problems(doc))


def test_a_name_repeated_from_another_language_is_not_of_this_one():
    """Switzerland's file gives every commune a "German" name, Genève's being Genève."""
    spec = record()["layers"]["admin3"]
    spec["names"] = [
        {"column": "de", "tag": "de", "unless": ["fr", "rm"]},
        {"column": "fr", "tag": "fr"},
        {"column": "rm", "tag": "rm"},
    ]

    def names(**given):
        attributes = {"de": "", "fr": "", "rm": ""} | given
        unit = units._unit("x", spec, attributes, Cleaner({}), {}, "de")
        return unit.name, unit.names

    assert names(de="Genève", fr="Genève") == ("Genève", {"fr": "Genève"})
    assert names(de="Biel", fr="Bienne") == ("Biel", {"de": "Biel", "fr": "Bienne"})
    assert names(de="Bern") == ("Bern", {"de": "Bern"})


def test_unless_names_columns_of_the_layer():
    doc = record()
    doc["layers"]["admin3"]["names"][0]["unless"] = ["elsewhere"]
    assert any("unless" in p for p in rec.problems(doc))


def test_geojson_a_service_gives_in_pages(tmp_path, monkeypatch):
    pytest.importorskip("pyogrio")
    geojson(tmp_path / "units.geojson")
    whole = json.loads((tmp_path / "units.geojson").read_text(encoding="utf-8"))
    half = len(whole["features"]) // 2
    parts = whole["features"][:half], whole["features"][half:]
    pages = [json.dumps(whole | {"features": p}).encode() + b"\n" for p in parts]
    given = {f"https://x.org/{i}": page for i, page in enumerate(pages)}
    monkeypatch.setattr(files.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(given[url]))
    raw = b"".join(pages)
    layer = record()["layers"]["admin3"]
    layer |= {"format": "geojson", "url": "https://x.org/0", "pages": ["https://x.org/1"]}
    layer |= {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
    doc = record(layers={"admin3": layer})
    assert not rec.problems(doc)
    assert files.read(layer, tmp_path, ["code"]).columns["code"] == [u[0] for u in UNITS]

    given["https://x.org/1"] = pages[0]  # the service changed between two pages
    with pytest.raises(rec.RecordError, match="not the record's"):
        files.read(layer, tmp_path / "other", ["code"])
    layer["format"] = "flatgeobuf"
    assert any("only geojson" in p for p in rec.problems(doc))


def test_pages_keep_their_coordinates(tmp_path):
    def page(epsg, unit):
        crs = {"type": "name", "properties": {"name": f"urn:ogc:def:crs:EPSG::{epsg}"}}
        return json.dumps({"type": "FeatureCollection", "crs": crs, "features": [{"id": unit}]})

    joined = tmp_path / "joined.geojson"
    joined.write_text(page(3035, 1) + "\n" + page(3035, 2), encoding="utf-8")
    files._join(joined)
    whole = json.loads(joined.read_text(encoding="utf-8"))
    assert whole["crs"]["properties"]["name"].endswith("3035")  # Portugal's: read as degrees without it
    assert [f["id"] for f in whole["features"]] == [1, 2]

    joined.write_text(page(3035, 1) + "\n" + page(4326, 2), encoding="utf-8")
    with pytest.raises(rec.RecordError, match="coordinates of the first"):
        files._join(joined)


# --- a shapefile among others in one zip, units merged since, two names in one column


def test_a_shapefile_is_read_in_its_zip(tmp_path):
    pyogrio = pytest.importorskip("pyogrio")
    geojson(tmp_path / "units.geojson")
    _, _, wkb, values = pyogrio.raw.read(tmp_path / "units.geojson", columns=["code", "name"])
    pyogrio.raw.write(
        tmp_path / "TOWNS.shp", wkb, values, ["code", "name"], geometry_type="Polygon", crs="EPSG:4326"
    )
    (tmp_path / "files").mkdir()
    raw = tmp_path / "files" / f"{'0' * 16}.zip"
    with zipfile.ZipFile(raw, "w") as z:
        for part in tmp_path.glob("TOWNS.*"):
            z.write(part, f"1/{part.name}")
        z.writestr("1/OTHER.shp", b"not read")
    layer = record()["layers"]["admin3"] | {"format": "shapefile", "member": "1/TOWNS.shp"}
    layer |= {"url": "https://example.com/1.zip", "size": raw.stat().st_size}
    assert rec.problems(record(layers={"admin3": layer}), "IDN") == []
    assert files.read(layer, tmp_path, ["code"]).columns["code"] == [u[0] for u in UNITS]


def test_the_names_of_a_shapefile_that_does_not_say_its_encoding(tmp_path):
    pyogrio = pytest.importorskip("pyogrio")
    geojson(tmp_path / "units.geojson")
    _, _, wkb, _ = pyogrio.raw.read(tmp_path / "units.geojson", columns=[])
    names = np.array(["Agliè", *("x" for _ in wkb[1:])], dtype=object)
    pyogrio.raw.write(
        tmp_path / "T.shp",
        wkb,
        [names],
        ["COMUNE"],
        geometry_type="Polygon",
        crs="EPSG:4326",
        encoding="utf-8",
    )
    (tmp_path / "files").mkdir()
    raw = tmp_path / "files" / f"{'0' * 16}.zip"
    with zipfile.ZipFile(raw, "w") as z:
        for part in ("T.shp", "T.shx", "T.dbf", "T.prj"):  # no T.cpg, as Istat's
            z.write(tmp_path / part, part)
    layer = record()["layers"]["admin3"] | {"format": "shapefile", "member": "T.shp", "encoding": "utf-8"}
    layer |= {"url": "https://example.com/1.zip", "size": raw.stat().st_size}
    assert rec.problems(record(layers={"admin3": layer}), "IDN") == []
    assert files.read(layer, tmp_path, ["COMUNE"]).columns["COMUNE"][0] == "Agliè"


@pytest.fixture
def local(tmp_path):
    """(a record of the kit's units read from a file, cache folder)."""
    (tmp_path / "files").mkdir()
    sha, size = geojson(tmp_path / "units.geojson")
    (tmp_path / "units.geojson").rename(tmp_path / "files" / f"{sha[:16]}.geojson")
    doc = record()
    doc["layers"]["admin3"] |= {"sha256": sha, "size": size}
    return doc, tmp_path


def test_units_a_later_law_merged_are_one(local):
    pytest.importorskip("shapely")
    doc, cache = local
    layer = doc["layers"]["admin3"] | {"merged": {"X001": "X002"}}
    table = files.read(layer, cache, ["code", "name"])
    assert table.columns == {"code": ["X002", "X003", "X004"], "name": ["Beta Lama", "San Jose", "Hutan"]}
    ring = np.vstack([p[0] for p in table.polys[0]])
    assert np.allclose((ring.min(axis=0), ring.max(axis=0)), ((-1, -1), (1, 0)), atol=1e-4)
    with pytest.raises(rec.RecordError, match="X009"):
        files.read(layer | {"merged": {"X001": "X009"}}, cache, ["code", "name"])
    # a number the law gave them, as Fürstenfeld's or Vienna's: two units or more have it, or it's a slip
    table = files.read(layer | {"merged": {"X001": "X009", "X003": "X009"}}, cache, ["code", "name"])
    assert sorted(table.columns["code"]) == ["X002", "X004", "X009"]
    chain = record(layers={"admin3": layer | {"merged": {"X001": "X002", "X002": "X003"}}})
    assert any("merged" in p for p in rec.problems(chain, "IDN"))


def test_two_names_in_one_column():
    names = [{"column": "name", "tag": "it", "matches": "^([^/]+)"}]
    names += [{"column": "name", "tag": "de", "matches": "/(.+)$"}]
    spec, clean = {"names": names}, Cleaner({"show_tag": "it"})
    both = units._unit("a:1", spec, {"name": "Merano/Meran"}, clean, {}, "it")
    assert (both.name, both.names["de"]) == ("Merano", "Meran")
    one = units._unit("a:2", spec, {"name": "Roma"}, clean, {}, "it")
    assert one.name == "Roma" and not one.names.get("de")


def test_a_name_that_reads_as_none_is_the_records_to_give():
    spec, clean = {"names": [{"column": "name", "tag": "it"}]}, Cleaner({"names": {"a:1": "None"}})
    assert units._unit("a:1", spec, {"name": ""}, clean, {}, "it").name == "None"
