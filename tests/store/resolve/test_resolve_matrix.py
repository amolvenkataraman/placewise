"""The cross-client resolver matrix (#21): placewise-store through placewise._core gives every
case's recorded resolution. npm's resolvePacks (web/core/test/resolve.test.mjs) and the Rust crate
(crates/placewise-store/src/resolver/tests.rs) check the same file, so the three agree."""

import json

import resolve_matrix
from resolve_kit import index

from placewise.store.resolve import Preferences, resolve


def test_the_matrix_is_current():
    recorded = json.loads(resolve_matrix.MATRIX.read_text(encoding="utf-8"))
    assert recorded == resolve_matrix.build(), "rerun: uv run python tests/store/resolve/resolve_matrix.py"


def test_the_matrix_covers_resolutions_and_refusals():
    cases = json.loads(resolve_matrix.MATRIX.read_text(encoding="utf-8"))["cases"]
    refused = [c for c in cases if "error" in c["expected"]]
    assert len(cases) > 250 and 9 <= len(refused) < len(cases) // 2
    assert any(c["expected"]["mixed_version"] for c in refused)
    assert any(len(c["expected"].get("optional", [])) for c in cases)


def test_the_dataclasses_carry_what_the_json_does():
    prefs = {"languages": ["local", "ta"], "regions": ["IN-TN"], "worldviews": ["IN"]}
    case = {"index": "kit", "preferences": prefs, "installed": {}, "allow_replace": True}
    doc = resolve_matrix.run(case, {"kit": index()})
    r = resolve(index(), Preferences.make(**prefs))
    assert [c.name for c in r.packs] == [c["name"] for c in doc["packs"]]
    assert [c.reasons for c in r.packs] == [tuple(c["reasons"]) for c in doc["packs"]]
    assert (r.download_bytes, r.installed_bytes) == (doc["download_bytes"], doc["installed_bytes"])
