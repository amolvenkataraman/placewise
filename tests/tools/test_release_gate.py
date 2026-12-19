"""The release gate: unapproved differences and git dependencies block it."""

import json

from placewise.tools.release import blockers, main

GEO = {"function": "f", "kind": "value", "reason": "r", "example": "e"}
APPROVAL = {"approved_by": "someone", "approval": "https://example.org/1"}
LOCK = '[[package]]\nname = "{}"\nversion = "1.0.0"\nsource = "{}"\n'


def _checkout(root, geo=(), lookups=(), lock=""):
    (root / "golden").mkdir(exist_ok=True)
    (root / "golden/geo-deviations.json").write_text(json.dumps({"deviations": list(geo)}))
    (root / "golden/approved-deviations.json").write_text(json.dumps({"deviations": list(lookups)}))
    (root / "Cargo.lock").write_text(lock)
    return root


def test_nothing_blocks_what_is_approved_and_released(tmp_path, capsys):
    released = LOCK.format("a", "registry+https://github.com/rust-lang/crates.io-index")
    root = _checkout(tmp_path, [GEO | APPROVAL], [{"field": "x", "reason": "r"}], released)
    assert blockers(root) == [] and main(root) == 0


def test_what_blocks_a_release_is_named(tmp_path, capsys):
    half = GEO | {"approved_by": "someone"}  # without a link to the approval
    pending = {"field": "x", "reason": "r", "pending": True}
    root = _checkout(tmp_path, [GEO, half], [pending], LOCK.format("geo", "git+https://example.org/geo#1"))
    assert blockers(root) == [
        "not approved: f value: r",
        "not approved: f value: r",
        "not approved: x: r",
        "a git dependency: geo (https://example.org/geo#1)",
    ]
    assert main(root) == 1 and "4 thing(s) block a release" in capsys.readouterr().out
