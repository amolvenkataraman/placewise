"""Measurements from a schema-2 index and a coverage report, and the planner's command line."""

import json

from packbuild.planner.__main__ import main
from packbuild.planner.estimate import PW_FACTOR, estimate


def _entry(kind, size, covers, requires=()):
    return {
        "version": "2026.11.1",
        "kind": kind,
        "size_bytes": size,
        "installed_bytes": 3 * size,
        "covers": covers,
        "requires": list(requires),
        "sources": ["src"],
    }


def _layer(features, per):
    return {"features": features, "attributes": {"name:en": {c: [n, n, 1.0] for c, n in per.items()}}}


def _inputs(tmp_path):
    index = {
        "schema": 1,
        "packs": {
            "world": _entry("base", 1_000_000, ["*"]),
            "usa": _entry("country", 2_000_000, ["US"]),
            "usa-zip": _entry("postal", 500_000, ["US"], ["usa"]),
            "eur-parks": _entry("parks", 100_000, ["DE", "FR", "LU"]),
        },
    }
    world = {
        "admin1": _layer(20, {"DE": 16, "FR": 4, "CYN": 1}),
        "countries": _layer(2, {"DE": 1, "FR": 1}),
        "cities": _layer(30, {"DE": 20, "FR": 10}),
        "airports": _layer(0, {}),
    }
    coverage = {
        "data_version": "2026.11.1",
        "worldviews": {"de_facto": {}, "IN": {}},
        "features": {
            "eur-parks/parks_national": _layer(4, {"DE": 3, "FR": 1}),
            "usa/states": _layer(51, {"US": 51}),
            **{f"world/{k}": v for k, v in world.items()},
        },
    }
    (tmp_path / "index.json").write_text(json.dumps(index))
    (tmp_path / "coverage.json").write_text(json.dumps(coverage))
    return tmp_path / "index.json", tmp_path / "coverage.json"


def test_todays_packs_become_units_and_multi_country_packs_split_by_feature_count(tmp_path):
    doc = estimate(*_inputs(tmp_path))
    units = {u["id"]: u for u in doc["units"]}
    assert doc["version"] == "2026.11.1"
    assert units["usa"]["bytes"] == round(2_000_000 * PW_FACTOR) and units["usa"]["fallback"] == ["world"]
    assert units["usa-zip"]["requires"] == ["usa"] and units["usa-zip"]["family"] == "zip"
    assert units["world"]["worldviews"] == ["IN", "de_facto"]
    # 3 parks in DE, 1 in FR, none in LU: LU gets no unit
    assert units["eur-parks/DE"]["bytes"] == round(100_000 * PW_FACTOR * 0.75)
    assert "eur-parks/LU" not in units


def test_planned_data_is_marked_placeholder(tmp_path):
    units = {u["id"]: u for u in estimate(*_inputs(tmp_path))["units"]}
    assert units["world-admin"]["provenance"] == "placeholder"
    assert units["admin2/DE"]["notes"].startswith("PLACEHOLDER")
    assert "admin2/CYN" not in units  # Natural Earth's own codes are no region
    assert units["names/world/de/DE"]["provenance"] == "placeholder"
    assert units["names/usa/fr/US"]["target"] == "usa"


def test_a_names_estimates_file_replaces_the_placeholders(tmp_path):
    names = [
        {
            "id": "n/de",
            "kind": "names",
            "region": "DE",
            "language": "fr",
            "target": "world",
            "bytes": 10,
            "installed_bytes": 20,
            "provenance": "measured",
        }
    ]
    (tmp_path / "names.json").write_text(json.dumps(names))
    units = estimate(*_inputs(tmp_path), names_path=tmp_path / "names.json")["units"]
    assert [u["id"] for u in units if u["kind"] == "names"] == ["n/de"]


def test_the_command_line_writes_the_plan_and_fails_over_budget(tmp_path, capsys):
    index, coverage = _inputs(tmp_path)
    measurements = tmp_path / "m.json"
    assert (
        main(["estimate", "--index", str(index), "--coverage", str(coverage), "--out", str(measurements)])
        == 0
    )
    assert main(["plan", str(measurements), "--out", str(tmp_path / "out")]) == 0
    plan = json.loads((tmp_path / "out" / "plan-2026.11.1.json").read_text())
    assert "schema2_archives" not in plan["assets"] and "index.json" in plan["assets"]["other"]
    assert {"world", "usa", "usa-zip", "world-admin"} <= set(plan["packs"])
    assert "release assets" in (tmp_path / "out" / "plan-2026.11.1.md").read_text()
    doc = json.loads(measurements.read_text())
    doc["policy"] = {"budget": 10}
    measurements.write_text(json.dumps(doc))
    assert main(["plan", str(measurements), "--out", str(tmp_path / "out2")]) == 1
    assert "over the budget of 10" in capsys.readouterr().err


def test_the_release_planned_names_the_plan_not_the_coverage_report(tmp_path):
    index_path, coverage_path = _inputs(tmp_path)
    index = json.loads(index_path.read_text())
    index_path.write_text(json.dumps({**index, "schema": 3, "version": "2026.12.1"}))
    assert estimate(index_path, coverage_path)["version"] == "2026.12.1"  # coverage measured 2026.11.1
