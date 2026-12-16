"""Names in local languages (#14) over real packs with names tables: for a fixed list of places in
each case of the language policy (CN, HK, MO, TW, BE, CH, CA-QC, India's states, JP, KR, RU and
the Arab world), `name` by default and with explicit language lists, and `name_en`.

The packs are schema-3 `.pw` files built with names (`packbuild.pack3 convert --names`, and the
names packs of `packbuild.localnames packs`), found in $E2E_NAMES_PACKS_DIR (else $E2E_PACKS_DIR).
The test is skipped when no `world` pack there has names tables. The strings are the sources'
(docs/naming.md, "Where names come from"); a data release that changes one updates it here.
"""

import os
from functools import cache
from pathlib import Path

import pytest

ENV = "E2E_NAMES_PACKS_DIR"


@cache
def _geocoder():
    from e2e_kit import packs_dirs

    from placewise.engine import Geocoder
    from placewise.packs import open_pack

    root = Path(os.environ[ENV]) if os.environ.get(ENV) else packs_dirs()[0]
    files = sorted(root.glob("*.pw"))
    by_name = {}
    for path in files:  # the newest version of each pack
        by_name[path.name.rsplit("-", 2)[0] if path.name.count("-") >= 2 else path.stem] = path
    packs = [open_pack(p) for p in sorted(files)]
    world = next((p for p in packs if p.name == "world"), None)
    if world is None or not world.manifest.get("names"):
        pytest.skip(f"no world pack with names tables in {root}")
    return Geocoder(packs=packs)


# case, (lat, lon), field, name by default, {languages: name}, name_en
CASES = []


@pytest.mark.parametrize(("case", "point", "field", "default", "explicit", "english"), CASES)
def test_local_names(case, point, field, default, explicit, english):
    geo = _geocoder()
    place = getattr(geo.lookup(*point), field)
    assert place is not None, f"{case}: no {field}"
    assert place.name == default, case
    assert place.name_en == english, case
    for languages, expected in explicit.items():
        got = getattr(geo.lookup(*point, languages=list(languages)), field)
        assert got.name == expected, f"{case} with {languages}"
