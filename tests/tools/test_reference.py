"""The reference tables the Rust core embeds (crates/placewise-engine/data/reference.json) stay
the Python package's, and the core keys every name in them as Python does."""

import json
from pathlib import Path

from placewise import _core
from placewise.constants._keys import city_key, key
from placewise.tools import reference

# the checkout's copy: reference.OUT is relative to the package, which the wheel tests import from
# site-packages (.github/workflows/wheels.yml)
OUT = Path(__file__).resolve().parents[2] / "crates" / "placewise-engine" / "data" / "reference.json"


def test_the_embedded_tables_are_current():
    stale = "run: uv run python -m placewise.tools.reference"
    assert reference.main(["--check", "--out", str(OUT)]) == 0, stale


def test_the_core_keys_every_table_name_as_python():
    t = json.loads(OUT.read_text(encoding="utf-8"))
    names = [n for c in t["countries"] for n in (c[3], *c[4])]
    for table in t["subregions"].values():
        names += [n for r in table["records"] for n in (r["name"], *r["aliases"])]
    for m in t["metros"]:
        names += [m["key"], m["name"], *m["aliases"], *(a for a, _ in m["city_aliases"])]
    names += [n for m in t["metros"] for n, _ in m["cities"]]
    names += [a[0] for a in t["city_aliases"]] + [a for a, _ in t["country_aliases"]]
    for text in names:
        assert _core.key(text) == key(text), text
        assert _core.city_key(text) == city_key(text), text
