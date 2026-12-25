"""The answers the Rust API's tests expect of official states (crates/placewise/tests/states.rs) are
this package's, over tests/engine's states_kit.

`python tests/search/test_rust_states_fixture.py` writes the packs and the answers anew."""

import json
import sys
from pathlib import Path

from placewise.engine import Geocoder

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "crates/placewise/tests/data"
PACKS = ("states-world", "states")
POINTS = [
    (0.53, -139.6),  # between the world pack's line and the official one
    (0.75, -139.6),  # a state the world pack has
    (0.75, -139.2),  # one it doesn't
    (0.75, -139.999),  # off the file's shore
    (0.75, -138.97),  # another country, where its file draws too far
    (5.0, -120.0),
]
BOXES = [(0.7, -139.65, 0.8, -139.55), (0.52, -139.65, 0.54, -139.55), (0.7, -139.4, 0.8, -139.2)]
IDS = ["iso:XA-N", "iso:XA-E"]
TEXTS = ["East Province", "North Province"]


def answers():
    geo = Geocoder(packs=[DATA / f"{name}.pw" for name in PACKS])
    return {
        "lookup": [{"at": at, "result": geo.lookup(*at).to_dict()} for at in POINTS],
        "area": [{"box": b, "result": geo.lookup_area(*b).to_dict()} for b in BOXES],
        "get": [{"id": i, "result": geo.get(i).to_dict()} for i in IDS],
        "find": [{"text": t, "result": [e.to_dict() for e in geo.find(t, geometry=True)]} for t in TEXTS],
    }


def test_the_rust_tests_expect_the_same_states():
    expected = json.loads((DATA / "answers-states.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(answers())) == expected
    ids = [c["result"]["admin1"]["id"] for c in expected["lookup"][:3]]
    assert ids == ["iso:XA-S", "iso:XA-N", "iso:XA-E"]


def write():
    import tempfile

    sys.path[:0] = [str(ROOT), str(ROOT / "tests/engine")]  # packbuild; the kits
    import states_kit as kit

    from packbuild.pack3.convert import convert

    with tempfile.TemporaryDirectory() as tmp:
        built = (kit.write_named_world(tmp), kit.write(tmp, "xaa-states", kit.UNITS, ["XA"]))
        for name, path in zip(PACKS, built, strict=True):
            (DATA / f"{name}.pw").unlink(missing_ok=True)
            convert(path, DATA / f"{name}.pw")
    text = json.dumps(answers(), ensure_ascii=False, indent=1)
    (DATA / "answers-states.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    write()
