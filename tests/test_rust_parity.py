"""docs/rust-api.md's table: every public name of the Python API has its Rust form there, or the
reason it has none (#44)."""

import re
from pathlib import Path

import pytest

import placewise
from placewise import world

ROOT = Path(__file__).resolve().parents[1]
TABLE = (ROOT / "docs/rust-api.md").read_text(encoding="utf-8").split("## Python and Rust")[1]
ROWS = [(re.findall(r"`([^`]+)`", a), b) for a, b in re.findall(r"^\| (`.+?) \| (.+) \|$", TABLE, re.M)]
SOURCES = [*(ROOT / "crates/placewise/src").glob("*.rs"), ROOT / "crates/placewise-engine/src/reference.rs"]


def public():
    methods = [n for n, v in vars(placewise.Geocoder).items() if callable(v) and not n.startswith("_")]
    return [
        *placewise.__all__,
        *(f"Geocoder.{n}" for n in methods),
        *(f"world.{n}" for n in world.__all__),
    ]


def test_every_python_name_is_in_the_table():
    listed = [name for names, _ in ROWS for name in names]
    assert sorted(listed) == sorted(public())


@pytest.mark.parametrize("names, rust", ROWS, ids=lambda v: v[0] if isinstance(v, list) else "")
def test_the_rust_forms_exist(names, rust):
    if rust.startswith("None: "):
        return
    item = re.match(r"`([^`]+)`", rust)[1]
    owner, _, member = item.rpartition("::")
    text = "\n".join(p.read_text(encoding="utf-8") for p in SOURCES)
    if owner:
        assert re.search(rf"pub (struct|enum) {owner}\b", text), f"{names}: no {owner}"
        assert re.search(rf"pub (fn )?{member}\b", text), f"{names}: no {item}"
    else:
        assert re.search(rf"pub (struct|enum|const|use .*as) {item}\b|pub use .*as {item};", text), (
            f"{names}: no {item}"
        )
