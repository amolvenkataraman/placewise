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
