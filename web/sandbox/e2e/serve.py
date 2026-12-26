"""`placewise sandbox` for the Playwright tests without real packs, over a tiny synthetic world (two
countries and a disputed area between them) and the test register
(tests/service/sandbox/decisions/). The page's wasm engine reads the packs.

    uv run python web/sandbox/e2e/serve.py [--port 8772]
    uv run python web/sandbox/e2e/serve.py --release DIR [--port 0]

    uv run python web/sandbox/e2e/serve.py --static DIR [--port 0]

With --release the packs are a release on a local web server, fetched as a real one is: the page
asks first, then loads each country's own pack with the map. DIR holds the cache, and what the test
does to the downloads: a file `hold-<pack>` there makes that pack's answer wait, `break-<pack>`
makes it fail, until the test deletes the file.

With --static the same release is a public Sandbox (placewise.tools.sandbox_site) over the page's
public build (web/sandbox/dist/static, `pnpm build:static`), served as Cloudflare would by
web/deploy/cloudflare/scripts/serve.mjs, whose request counts go to DIR/counts.json when it stops.
"""

import argparse
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from placewise.cli import main
from placewise.model import Feature, Outline
from placewise.packs import LayerData, write_pack

ROOT = Path(__file__).resolve().parents[3]
REGISTER = ROOT / "tests" / "service" / "sandbox" / "decisions"
VERSION, CREATED = "2026.12", "2026-12-01T00:00:00Z"
BASE = {"covers": ["*"], "requires": [], "fallback": []}


def box(south, west, north, east):
    ring = np.array([[south, west], [south, east], [north, east], [north, west]], dtype=float)
    return Feature(outlines=(Outline((ring,)),), properties={})


def square(lat, lon, half):
    return box(lat - half, lon - half, lat + half, lon + half)


def layer(name, rows):
    """A polygon layer of (properties, feature) rows."""
    columns = {key: [row[key] for row, _ in rows] for key in rows[0][0]}
    features = [feature for _, feature in rows]
    return LayerData(name=name, kind="polygon", columns=columns, sources=("synthetic",), features=features)


def world_layers():
    ukraine = {"id": "iso:UA", "name": "Ukraine", "iso2": "UA", "iso3": "UKR", "adm0_a3": "UKR",
               "adm0_a3_ru": "UKR", "adm0_a3_ua": "UKR"}  # fmt: skip
    russia = {"id": "iso:RU", "name": "Russia", "iso2": "RU", "iso3": "RUS", "adm0_a3": "RUS",
              "adm0_a3_ru": "RUS", "adm0_a3_ua": "RUS"}  # fmt: skip
    # Ukraine's outline takes in Crimea, as Natural Earth's does; the disputed area says who holds it
    countries = layer("countries", [(ukraine, square(48.5, 32, 4.5)), (russia, square(55, 42, 4))])
    crimea = {"id": "area:Crimea", "name": "Crimea", "adm0_a3": "RUS", "adm0_a3_ru": "RUS",
              "adm0_a3_ua": "UKR"}  # fmt: skip
    return [countries, layer("worldviews", [(crimea, square(45.2, 34.2, 1))])]


def admin1():
    def row(code, name, country, a3):
        return {"id": f"iso:{country}-{code}", "name": name, "country": country, "code": code, "adm0_a3": a3}

    return layer(
        "admin1",
        [
            (row("30", "West", "UA", "UKR"), box(44, 27.5, 53, 32)),
            (row("40", "East", "UA", "UKR"), box(44, 32, 53, 36.5)),
            (row("50", "North", "RU", "RUS"), box(51, 38, 59, 46)),
        ],
    )


def admin2(country, boxes):
    rows = [
        ({"id": f"test:{country}:{n}", "name": n, "country": country, "type": "district"}, box(*b))
        for n, b in boxes.items()
    ]
    return [layer("admin2", rows)]


def cities():
    columns = {
        "id": ["geonames:1"], "name": ["Midtown"], "asciiname": ["Midtown"], "country": ["UA"],
        "admin1": ["40"], "admin1_name": ["East"], "population": np.array([500000]), "feature_code": ["PPLA"],
    }  # fmt: skip
    return LayerData("cities", "point", columns, ("synthetic",), lat=np.array([49.0]), lon=np.array([34.0]))


def write_release(folder):
    """The release's files in `folder`: the base packs and one pack per country."""
    for path in ("tests/service", "tests/service/sandbox", "."):
        sys.path.insert(0, str(ROOT / path))
    from release_kit import publish

    sea = {"id": "ne:marine:1", "name": "Test Sea", "type": "sea"}
    districts = {"Upper": (48.5, 32, 53, 36.5), "Lower": (44, 32, 48.5, 36.5)}
    packs = {
        "world-admin": ("admin", BASE, [*world_layers(), admin1()]),
        "world": ("base", BASE, [*world_layers(), admin1(), cities()]),
        "world-water": ("water", BASE, [layer("marine", [(sea, box(40, 28, 43, 36))])]),
        "ukr": ("country", {**BASE, "covers": ["UA"]}, admin2("UA", districts)),
        "rus": ("country", {**BASE, "covers": ["RU"]}, admin2("RU", {"Far": (51, 38, 59, 46)})),
    }
    built = [
        write_pack(
            folder.parent / "built", name, VERSION, layers, created=CREATED, about={"kind": kind, **about}
        )
        for name, (kind, about, layers) in packs.items()
    ]
    country = {"level": 2, "why": "a test", "extras": [0], "land_km2": 1000, "languages": ["uk"], "gaps": []}
    gap = {"kind": "accuracy", "text": "The city is <b>not</b> a boundary."}
    shares = {"admin1": 1.0, "admin2": 0.9, "locality": 0.5}
    publish(
        folder,
        VERSION,
        built,
        {
            "kind": "placewise-coverage", "schema": 1, "version": VERSION, "computed": "2026-12-01",
            "names_version": None, "levels": [], "extras": ["counties and districts"], "views": {},
            "languages": {"uk": 2}, "sources": {"synthetic": {"retrieved": "2026-12-01", "packs": ["world"]}},
            "countries": {
                "UA": {**country, "name": "Ukraine", "population": 40000000, "depth": 2, "shares": shares,
                       "names": {"city": [10, 0.5, 0.9]}, "gaps": [gap]},
                "RU": {**country, "name": "Russia", "population": 140000000, "depth": 1,
                       "shares": {"admin1": 1.0}},
            },
        },
    )  # fmt: skip


def release_host(folder, control):
    """A release_kit Host that does what the files in `control` say."""
    from release_kit import Host

    class Watched:
        """A set of file names, decided by the files in `control`."""

        def __contains__(self, name):
            pack = name.rsplit("-", 1)[0]
            while (control / f"hold-{pack}").exists():
                time.sleep(0.05)
            return (control / f"break-{pack}").exists()

    host = Host(folder)
    host.broken = Watched()
    return host


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", default="8772")
    parser.add_argument("--release", type=Path, metavar="DIR")
    parser.add_argument("--static", type=Path, metavar="DIR")
    args = parser.parse_args()
    if args.static:
        from placewise.tools.sandbox_site import build_site

        write_release(args.static / VERSION)
        site = args.static / "site"
        build_site([args.static / VERSION], site, web=ROOT / "web/sandbox/dist/static", decisions=REGISTER)
        serve_js = ROOT / "web/deploy/cloudflare/scripts/serve.mjs"
        node = shutil.which("node") or "node"
        command = [node, str(serve_js), "--site", str(site), "--port", args.port]
        os.execv(node, [*command, "--count", str(args.static / "counts.json")])
    serve = ["sandbox", "--port", args.port, "--decisions", str(REGISTER)]
    if args.release:
        tempfile.tempdir = str(args.release)  # the cache goes there, not beside the user's own
        write_release(args.release / VERSION)
        host = release_host(args.release / VERSION, args.release)
        sys.exit(main([*serve, "--index-url", host.url.replace("index.json", "index-v3.json")]))
    with tempfile.TemporaryDirectory() as tmp:
        pack = write_pack(Path(tmp), "world", "2026.11", world_layers(), created="2026-11-17T00:00:00Z")
        sys.exit(main([*serve, "--packs", str(pack)]))
