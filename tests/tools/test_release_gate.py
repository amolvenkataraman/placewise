"""The release gate: unapproved differences and git dependencies block it."""

import json

import pytest

from placewise.tools.release import blockers, main, semver

GEO = {"function": "f", "kind": "value", "reason": "r", "example": "e"}
APPROVAL = {"approved_by": "someone", "approval": "https://example.org/1"}
LOCK = '[[package]]\nname = "{}"\nversion = "1.0.0"\nsource = "{}"\n'


def _checkout(
    root, geo=(), lookups=(), lock="", python="0.3.0", cargo="0.3.0", npm="0.3.0", dep=', version = "0.3.0"'
):
    (root / "golden").mkdir(exist_ok=True)
    (root / "golden/geo-deviations.json").write_text(json.dumps({"deviations": list(geo)}))
    (root / "golden/approved-deviations.json").write_text(json.dumps({"deviations": list(lookups)}))
    (root / "Cargo.lock").write_text(lock)
    (root / "src/placewise").mkdir(parents=True, exist_ok=True)
    (root / "web/core").mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(f'[project]\nversion = "{python}"\n')
    (root / "src/placewise/__init__.py").write_text(f'__version__ = "{python}"\n')
    (root / "Cargo.toml").write_text(
        f'[workspace.package]\nversion = "{cargo}"\n[workspace.dependencies]\n'
        f'placewise-pack = {{ path = "crates/placewise-pack"{dep} }}\n'
    )
    (root / "web/core/package.json").write_text(json.dumps({"version": npm}))
    return root


def test_nothing_blocks_what_is_approved_and_released(tmp_path, capsys):
    released = LOCK.format("a", "registry+https://github.com/rust-lang/crates.io-index")
    root = _checkout(tmp_path, [GEO | APPROVAL], [{"field": "x", "reason": "r"}], released)
    assert blockers(root) == [] and main([str(root)]) == 0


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
    assert main([str(root)]) == 1 and "4 thing(s) block a release" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("python", "want"),
    [
        ("0.3.0", "0.3.0"),
        ("0.3.0rc1", "0.3.0-rc.1"),
        ("0.1.0a2", "0.1.0-alpha.2"),
        ("0.3.0.dev0", "0.3.0-dev.0"),
    ],
)
def test_one_version_in_both_spellings(python, want):
    assert semver(python) == want


def test_versions_that_differ_block_a_release(tmp_path):
    root = _checkout(tmp_path, cargo="0.2.0", npm="0.0.0", dep="")
    assert [p.split(" (pyproject")[0] for p in blockers(root)] == [
        "Cargo.toml has version 0.2.0, not 0.3.0",
        "Cargo.toml's dependency placewise-pack has version None, not 0.3.0",
        "web/core/package.json has version 0.0.0, not 0.3.0",
    ]


def test_the_tag_is_the_version(tmp_path):
    rc = {"python": "0.3.0rc1", "cargo": "0.3.0-rc.1", "npm": "0.3.0-rc.1", "dep": ', version = "0.3.0-rc.1"'}
    root = _checkout(tmp_path, **rc)
    assert blockers(root, "v0.3.0-rc.1") == []
    assert blockers(root, "v0.3.0") == ["the tag is v0.3.0, the version's is v0.3.0-rc.1"]
    dev = {k: v.replace("rc.1", "dev.0").replace("rc1", ".dev0") for k, v in rc.items()}
    root = _checkout(tmp_path, **dev)
    assert blockers(root) == []
    assert blockers(root, "v0.3.0-dev.0") == ["0.3.0.dev0 is a development version: set the release's"]
