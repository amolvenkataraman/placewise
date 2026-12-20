"""Names no pack may carry for a place: `excluded_aliases` of placewise-data's
`datasets/names/overrides.json`, forms that take a side on a contested place ("Taiwan Province, PRC",
0054) or that only the country table reads (0066), and names replaced by another.

A row holds for the text whatever language a source gives it in. The names tables drop them
(packbuild.localnames.ship.curated), the world pack's alias columns too (packbuild.world_aliases), and
with the columns the search index and world-admin. `problems` reads the built packs again, which
packbuild.release does before every release:

    python -m packbuild.excluded_names PACK.pw...
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from placewise.constants._keys import city_key
from placewise.packs import open_pack

from . import datasets
from .pack3.convert import fids

FILE = ("names", "overrides.json")
COLUMNS = ("name", "asciiname", "name_local", "aliases", "former_names", "abbreviations")


def load(path=None):
    """{place id: [excluded name]} of `path` (default: the datasets'); {} without the file."""
    path = Path(path) if path is not None else datasets.path(*FILE)
    if not path.is_file():
        return {}
    out = {}
    for row in json.loads(path.read_text(encoding="utf-8"))["excluded_aliases"]:
        out.setdefault(row["id"], []).append(row["name"])
    return out


def keys(excluded, ident):
    """The search keys (`city_key`) of a place's excluded names."""
    return {city_key(n) for n in excluded.get(ident, ())}


def problems(path, excluded):
    """Where the pack at `path` carries an excluded name of a place: one line each."""
    pack = open_pack(path)
    if not excluded:
        return []
    wanted = {ident: keys(excluded, ident) for ident in excluded}
    out = []
    if pack.manifest.get("kind") != "names":  # a names pack has no rows: its layers are its target's
        for name, layer in pack.layers.items():
            if "id" in layer.fields:
                out += _columns(pack, name, layer, wanted)
                out += _index(pack, name, layer, excluded)
    for name in pack.manifest.get("names", {}).get("layers", {}):
        out += _table(pack, name, wanted)
    return [f"{Path(path).name}: {p}" for p in dict.fromkeys(out)]


def _rows(layer, wanted):
    return [(ident, int(r)) for ident in wanted for r in layer.find("id", ident)]


def _columns(pack, name, layer, wanted):
    for ident, row in _rows(layer, wanted):
        for column in COLUMNS:
            if column in layer.fields:
                for text in str(layer.value(column, row) or "").split("|"):
                    if city_key(text) in wanted[ident]:
                        yield f"{name}/{column} gives {ident} the excluded name {text!r}"


def _index(pack, name, layer, excluded):
    if pack.names is None or name not in pack.names.layers:
        return
    at = pack.names.layers.index(name)
    for ident, row in _rows(layer, excluded):
        for text in excluded[ident]:
            found = pack.names.exact(text)
            if bool(((found.layer == at) & (found.row == row)).any()):
                yield f"the search index finds {ident} by the excluded name {text!r}"


def _table(pack, name, wanted):
    """The names table of layer `name`: by row in a location pack, by fid in a names pack."""

    def array(part):
        return np.asarray(pack._core.array(f"{name}/names/{part}"))

    text, strings = array("text"), pack._core.pack.section(f"{name}/names/strings")
    if pack.manifest.get("kind") == "names":
        fid = array("fid")
        runs = {i: np.flatnonzero(fid == f) for i, f in zip(wanted, fids(wanted), strict=True)}
    else:
        start = array("start")
        runs = {i: range(int(start[r]), int(start[r + 1])) for i, r in _rows(pack[name], wanted)}
    for ident, entries in runs.items():
        for e in entries:
            at = int(text[e])
            found = strings[at : strings.index(b"\0", at)].decode()
            if city_key(found) in wanted[ident]:
                yield f"{name}'s names table gives {ident} the excluded name {found!r}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("packs", nargs="+", type=Path, metavar="PACK")
    ap.add_argument("--overrides", type=Path, help="overrides.json (default: the datasets')")
    args = ap.parse_args(argv)
    excluded = load(args.overrides)
    if not excluded:
        ap.error("no excluded names found: check out placewise-data, or give --overrides")
    found = [p for path in args.packs for p in problems(path, excluded)]
    print("\n".join(found) or f"{len(args.packs)} packs carry no excluded name")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
