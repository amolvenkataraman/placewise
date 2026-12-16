"""`placewise sandbox` for the Playwright smoke test without real packs: a tiny synthetic world pack
(two countries and a disputed area between them) and the test register
(tests/service/sandbox/decisions/). The page's wasm engine reads the pack; the smoke test's stub
answers /v1/lookup for ?engine=http.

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


def layer(name, rows):
    """A polygon layer of (properties, feature) rows."""
    columns = {key: [row[key] for row, _ in rows] for key in rows[0][0]}
    features = [feature for _, feature in rows]
    return LayerData(name=name, kind="polygon", columns=columns, sources=("synthetic",), features=features)


def write_world(folder):
    ukraine = {"id": "iso:UA", "name": "Ukraine", "iso2": "UA", "iso3": "UKR", "adm0_a3": "UKR",
               "adm0_a3_ru": "UKR", "adm0_a3_ua": "UKR"}  # fmt: skip
    russia = {"id": "iso:RU", "name": "Russia", "iso2": "RU", "iso3": "RUS", "adm0_a3": "RUS",
              "adm0_a3_ru": "RUS", "adm0_a3_ua": "RUS"}  # fmt: skip
    # Ukraine's outline takes in Crimea, as Natural Earth's does; the disputed area says who holds it
    countries = layer("countries", [(ukraine, square(48.5, 32, 4.5)), (russia, square(55, 42, 4))])
    crimea = {"id": "area:Crimea", "name": "Crimea", "adm0_a3": "RUS", "adm0_a3_ru": "RUS",
              "adm0_a3_ua": "UKR"}  # fmt: skip
    worldviews = layer("worldviews", [(crimea, square(45.2, 34.2, 1))])
    return write_pack(folder, "world", "2026.11", [countries, worldviews], created="2026-11-17T00:00:00Z")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", default="8772")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        pack = write_world(Path(tmp))
        sys.exit(main(["sandbox", "--port", args.port, "--packs", str(pack), "--decisions", str(REGISTER)]))
