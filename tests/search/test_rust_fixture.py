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
# tests/engine's municipal_kit: official and drawn towns, drawn postcode areas, outlines across them
MUNICIPAL_PACKS = ("municipal-world", "municipal-towns", "municipal")
MUNICIPAL_POINTS = [
    (0.75, -139.365),  # Tinyville, where Alpha City's outline crosses its limit
    (0.75, -139.65),  # a ward of Alpha City
    (0.52, -139.95),  # a unit with no world city
    (0.52, -139.999),  # off its shore
    (0.40, -139.80),  # a unit that is no town
    (0.20, -139.50),  # a drawn town and postcode area
    (0.095, -139.5),  # near them, inland
    (0.002, -139.5),  # on the coast, by a drawn town
    (0.765, -139.5),  # by a smaller place inside Alpha City
    (0.20, -139.20),  # a drawn town that is a world city
]
MUNICIPAL_BOXES = [
    (0.70, -139.39, 0.80, -139.31),
    (0.70, -139.42, 0.72, -139.38),
    (0.2, -139.41, 0.21, -139.39),
]
MUNICIPAL_IDS = ["xaa:4", "drawn:XA:2", "postal:XA:A900"]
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


def municipal_answers():
    geo = Geocoder(packs=[DATA / f"{name}.pw" for name in MUNICIPAL_PACKS])
    return {
        "lookup": [{"at": at, "result": geo.lookup(*at).to_dict()} for at in MUNICIPAL_POINTS],
        "area": [{"box": b, "result": geo.lookup_area(*b).to_dict()} for b in MUNICIPAL_BOXES],
        "get": [{"id": i, "result": geo.get(i).to_dict()} for i in MUNICIPAL_IDS],
    }


def test_the_rust_tests_expect_the_same_towns():
    expected = json.loads((DATA / "answers-municipal.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(municipal_answers())) == expected
    assert expected["lookup"][5]["result"]["matches"]["city"]["derived"] is True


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
    from tests.engine import municipal_kit
    from tests.engine.lookup_water_kit import write_water
    from tests.engine.parks_kit import write_parks
    from tests.engine.towns_kit import write_towns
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
        kit = municipal_kit
        layers = [kit.official(), kit.drawn(), kit.areas()]
        built = (
            kit.write_named_world(f"{tmp}/municipal"),
            write_towns(f"{tmp}/municipal", kit.STRETCHED),
            kit.write(f"{tmp}/municipal", "xaa", layers, ("XA", "XC")),
        )
        for name, path in zip(MUNICIPAL_PACKS, built, strict=True):
            (DATA / f"{name}.pw").unlink(missing_ok=True)
            convert(path, DATA / f"{name}.pw")
    for name, found in (("answers", answers()), ("answers-municipal", municipal_answers())):
        text = json.dumps(found, ensure_ascii=False, indent=1)
        (DATA / f"{name}.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    write()
