"""The answers the Rust API's tests expect (crates/placewise/tests/geocoder.rs) are this package's.

`python tests/search/test_rust_fixture.py` writes the packs and the answers anew."""

import json
import sys
from pathlib import Path

from placewise.engine import Geocoder

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "crates/placewise/tests/data"
PACKS = ("world", "alpha", "parkspots")
AREA_PACKS = {"water": "world-water", "parks": "usa-parks"}  # tests/engine's, for the labels of areas
POINTS = [
    (0.75, -138.25),
    (0.2, -138.9),
    (0.5, -139.0),
    (1.5, -137.5),
    (0.0, 0.0),
    (40.0, -30.0),
    (-89.9, 179.9),
]
BOXES = [(0.7, -138.3, 0.8, -138.2), (0.1, -139.5, 1.9, -137.1), (0.7501, -138.2501, 0.7502, -138.25)]
TEXTS = [
    ("Alpha City", False),
    ("Riv", True),
    ("XAI", False),
    ("0.75, -138.25", False),
    ("XA", False),
    ("nowhere at all", False),
]


def answers():
    geo = Geocoder(packs=[DATA / f"{name}.pw" for name in PACKS])
    return {
        "lookup": [
            {"at": at, "near": near, "result": geo.lookup(*at, near=near).to_dict()}
            for at in POINTS
            for near in (True, False)
        ],
        "area": [{"box": b, "result": geo.lookup_area(*b).to_dict()} for b in BOXES],
        "find": [
            {
                "text": text,
                "prefix": prefix,
                "result": [e.to_dict() for e in geo.find(text, prefix=prefix, geometry=True)],
            }
            for text, prefix in TEXTS
        ],
    }


def test_the_rust_tests_expect_this_packages_answers():
    expected = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(answers())) == expected
    assert all(c["result"] for c in expected["find"][:5]), "a search of the fixture finds nothing"


def test_the_rust_tests_retired_ids_are_search_kits():
    from placewise import _core
    from tests.search.search_kit import RETIRED

    want = [(e["id"], e["to"], e["note"]) for e in RETIRED["entries"]]
    assert _core.Pack(str(DATA / "alpha-retired.pw")).retired() == want


def write():
    import tempfile

    sys.path.insert(0, str(ROOT))  # packbuild, tests
    from packbuild.pack3.convert import convert

    sys.path.insert(0, str(ROOT / "tests/engine"))  # lookup_kit
    from tests.engine.lookup_water_kit import write_water
    from tests.engine.parks_kit import write_parks
    from tests.search.search_kit import write_packs, write_retired

    DATA.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        write_packs(tmp)
        for name in PACKS:
            (DATA / f"{name}.pw").unlink(missing_ok=True)
            convert(Path(tmp) / f"{name}-2026.11", DATA / f"{name}.pw")
        # the alpha pack carrying search_kit.RETIRED, for geocoder.rs's retired ids
        (DATA / "alpha-retired.pw").unlink(missing_ok=True)
        write_retired(tmp, DATA / "alpha-retired.pw")
        write_water(tmp, reservoirs=True)
        write_parks(tmp)
        for name, pack in AREA_PACKS.items():
            (DATA / f"{name}.pw").unlink(missing_ok=True)
            convert(Path(tmp) / f"{pack}-2026.11", DATA / f"{name}.pw")
    text = json.dumps(answers(), ensure_ascii=False, indent=1)
    (DATA / "answers.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    write()
