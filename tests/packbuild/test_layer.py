from packbuild.layer import LayerData


def test_layerdata_is_the_writers():
    layer = LayerData(
        "cities", "point", {"id": ["geonames:1"], "name": ["A"]}, ("geonames",), lat=[1.0], lon=[2.0]
    )
    assert layer.name == "cities" and layer.kind == "point"
    assert layer.features is None and layer.types == {} and layer.nulls == {} and layer.cell_deg == 1.0


def _spots():
    columns = {"id": ["x:1"], "name": ["A"]}
    return LayerData("spots", "point", columns, ("naturalearth",), lat=[1.0], lon=[2.0])


def test_created_is_fixed_by_the_version_not_the_clock(tmp_path, monkeypatch):
    import json

    from packbuild import layer

    monkeypatch.delenv(layer.SOURCE_DATE_EPOCH, raising=False)
    assert layer.created_for("2026.12") == layer.created_for("2026.12.1") == "2026-12-01T00:00:00Z"
    a = layer.write_pack(tmp_path / "a", "demo", "2026.12", [_spots()])
    b = layer.write_pack(tmp_path / "b", "demo", "2026.12", [_spots()])
    assert (a / "pack.json").read_bytes() == (b / "pack.json").read_bytes()
    assert json.loads((a / "pack.json").read_text())["created"] == "2026-12-01T00:00:00Z"
    kept = layer.write_pack(tmp_path / "c", "demo", "2026.12", [_spots()], created="2026-12-15T00:00:00Z")
    assert json.loads((kept / "pack.json").read_text())["created"] == "2026-12-15T00:00:00Z"


def test_source_date_epoch_wins(monkeypatch):
    from packbuild import layer

    monkeypatch.setenv(layer.SOURCE_DATE_EPOCH, "1765843200")
    assert layer.created_for("2026.12") == "2025-12-16T00:00:00Z"
