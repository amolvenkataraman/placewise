"""`placewise sandbox` for the Playwright smoke test without real packs: a tiny synthetic world pack
(a country and a disputed area) and the test register (tests/service/sandbox/decisions/). The smoke
test answers /v1/lookup itself in this mode.

    uv run python web/sandbox/e2e/serve.py [--port 8772]
"""

import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np

from placewise.cli import main
from placewise.model import Feature, Outline
from placewise.packs import LayerData, write_pack

ROOT = Path(__file__).resolve().parents[3]
REGISTER = ROOT / "tests" / "service" / "sandbox" / "decisions"


def square(lat, lon, half):
    south, north, west, east = lat - half, lat + half, lon - half, lon + half
    ring = np.array([[south, west], [south, east], [north, east], [north, west]])
    return Feature(outlines=(Outline((ring,)),), properties={})


def layer(name, row, feature):
    columns = {key: [value] for key, value in row.items()}
    return LayerData(name=name, kind="polygon", columns=columns, sources=("synthetic",), features=[feature])


def write_world(folder):
    ukraine = {"id": "iso:UA", "name": "Ukraine", "adm0_a3": "UKR", "adm0_a3_ru": "UKR"}
    countries = layer("countries", ukraine, square(49, 32, 4))
    worldviews = layer(
        "worldviews",
        {"id": "area:Crimea", "name": "Crimea", "adm0_a3": "RUS", "adm0_a3_ru": "RUS", "adm0_a3_ua": "UKR"},
        square(45.2, 34.2, 1),
    )
    return write_pack(folder, "world", "2026.11", [countries, worldviews], created="2026-11-17T00:00:00Z")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", default="8772")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        pack = write_world(Path(tmp))
        sys.exit(main(["sandbox", "--port", args.port, "--packs", str(pack), "--decisions", str(REGISTER)]))
