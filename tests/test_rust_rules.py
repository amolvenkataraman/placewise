"""The Rust crates' rules of docs/code-structure.md ("Rust crates"), checked on their manifests:
dependencies point one way, every crate takes the workspace lints, and the crates with their own
clippy.toml keep the workspace's maths and hash-order rules."""

from pathlib import Path

import pytest

from placewise.config._toml import TomlUnavailableError, toml_module

ROOT = Path(__file__).resolve().parents[1]
CRATES = ROOT / "crates"
# which placewise crates each crate may depend on
ALLOWED = {
    "placewise-pack": set(),
    "placewise-engine": {"placewise-pack"},
    "placewise-search": {"placewise-pack", "placewise-engine"},
    # the one API every binding answers through (#44)
    "placewise": {"placewise-pack", "placewise-engine", "placewise-search", "placewise-files"},
    "placewise-files": {"placewise-pack"},  # packs on disk, memory-mapped
    "placewise-store": {"placewise-pack"},  # checks and inflates schema-3 files
    # the schema-3 writer: build side only (it links C zstd), never on the wasm path
    "placewise-packwrite": {"placewise-pack"},
    "placewise-py": {
        "placewise",
        "placewise-files",
        "placewise-pack",
        "placewise-engine",
        "placewise-search",
        "placewise-store",
        "placewise-packwrite",
    },
    # placewise-store without its `install` feature: the pack resolver alone (pure, no files)
    "placewise-wasm": {"placewise", "placewise-pack", "placewise-engine", "placewise-store"},
    # a data pack to compile in, outside the workspace (its version is the data's)
    "placewise-world-admin": set(),
}
# crates that open files or run threads: their clippy.toml drops only those rules
OWN_CLIPPY = ("placewise-files", "placewise-store", "placewise-py", "placewise-packwrite")
CORE_ONLY = ("std::fs::", "std::thread::")


@pytest.fixture(scope="module")
def toml():
    try:
        return toml_module()
    except TomlUnavailableError:
        pytest.skip("no TOML parser (Python 3.10 without tomli)")


def _load(toml, path):
    return toml.loads(path.read_text(encoding="utf-8"))


def test_every_crate_is_known():
    assert sorted(p.name for p in CRATES.iterdir() if (p / "Cargo.toml").is_file()) == sorted(ALLOWED)


@pytest.mark.parametrize("crate", sorted(ALLOWED))
def test_dependencies_point_one_way(toml, crate):
    manifest = _load(toml, CRATES / crate / "Cargo.toml")
    deps = {d for d in manifest.get("dependencies", {}) if d.startswith("placewise")}
    assert deps <= ALLOWED[crate], f"{crate} may not depend on {sorted(deps - ALLOWED[crate])}"
    if crate == "placewise-world-admin":  # no member of the workspace, and a few constants
        return
    assert manifest.get("lints") == {"workspace": True}, f"{crate} must take the workspace lints"


@pytest.mark.parametrize("crate", OWN_CLIPPY)
def test_own_clippy_rules_differ_only_by_filesystem_and_threads(toml, crate):
    def paths(path):
        return {m["path"]: m["reason"] for m in _load(toml, path)["disallowed-methods"]}

    workspace = paths(ROOT / "clippy.toml")
    expected = {p: r for p, r in workspace.items() if not p.startswith(CORE_ONLY)}
    assert paths(CRATES / crate / "clippy.toml") == expected


def test_transcendentals_are_disallowed(toml):
    rules = {m["path"] for m in _load(toml, ROOT / "clippy.toml")["disallowed-methods"]}
    for name in ("sin", "cos", "atan2", "exp", "ln", "powf", "hypot"):
        assert {f"f64::{name}", f"f32::{name}"} <= rules


def test_the_wasm_build_takes_only_the_store_s_resolver(toml):
    workspace = _load(toml, ROOT / "Cargo.toml")["workspace"]["dependencies"]["placewise-store"]
    assert workspace.get("default-features") is False, "placewise-store's `install` must be opt-in"
    wasm = _load(toml, CRATES / "placewise-wasm" / "Cargo.toml")["dependencies"]["placewise-store"]
    assert wasm == {"workspace": True}, "placewise-wasm may not turn on placewise-store's features"
