"""Search over every name (#14): the search index written with the multilingual key form and the
names tables' names (docs/search.md, "Every name").

    python -m packbuild.searchnames augment PACK_DIR --names FILE --out DIR

copies a schema-2 pack directory (hard links, so it costs no space) and, when the names table gives
its features names, rewrites its search index,
`names/`: the entries the pack's spec gives (packbuild/name_specs.py), plus every name the names
table file gives the pack's own features (`where` == `location`; other names than display names at
OTHER_NAME_RANK of the feature's rank), all keyed with the `nfkc1` form
(placewise._core.search_keys). `python -m packbuild.pack3 convert` of the new directory carries the
index into schema 3 unchanged.

A names pack's names are searched through a search index of its own, keyed by `fid`
(packbuild.localnames.ship.search), which the search crate attaches to its target's index.

The names table file (`names-<version>.tsv.gz`, packbuild.localnames): a header `pack layer id
region tag text kind source where`, then one row per name.
"""

import argparse
import gzip
import json
import os
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from placewise.constants import names as nc
from placewise.packs import NameData, open_pack
from placewise.packs._names import write as names_write
from placewise.packs.writer import _file_entry, _relative_files, _save, _write_json

from . import lockfile
from . import names as index_names

COLUMNS = ("pack", "layer", "id", "region", "tag", "text", "kind", "source", "where")
LOCATION, NAMES = "location", "names"
# a names-table kind -> the search index's name kind
NAME_KIND = {
    "official": "official",
    "local": "official",
    "alias": "alias",
    "transliteration": "alias",
    "former": "former",
    "abbreviation": "abbreviation",
}
# the rank an alias, transliteration, former name or abbreviation of the names table enters a
# location pack's index with, of its feature's: Wikidata's and GeoNames' other names are searched,
# but "Waterloo", Austin's former name, must not outrank Waterloo, Ontario (display names, and the
# pack's own names, keep the feature's rank)
OTHER_NAME_RANK = 0.5


def _searched(row, shown):
    """(search name kind, rank weight) of a names-table row: its tag's display name (the first
    official or local name of the feature in that tag; `shown` keeps the (layer, id, tag) seen)
    is an official name at the feature's rank; any other name enters as NAME_KIND maps it, an
    official or local name after the first as an alias, at OTHER_NAME_RANK."""
    kind = NAME_KIND.get(row["kind"])
    if row["kind"] in ("official", "local"):
        key = (row["layer"], row["id"], row["tag"])
        if key not in shown:
            shown.add(key)
            return kind, 1.0
        return "alias", OTHER_NAME_RANK
    return kind, OTHER_NAME_RANK


NAME_COLUMNS = ("text", "layer", "row", "kind", "rank", "name_kind")  # NameData's per-entry fields


def read_names(path, pack=None, where=None):
    """The rows of a names table file as dicts, only those of `pack` and `where` when given."""
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        if tuple(head[: len(COLUMNS)]) != COLUMNS:
            raise ValueError(f"{path}: header must start {' '.join(COLUMNS)}, got {head}")
        for line in f:
            row = dict(zip(head, line.rstrip("\n").split("\t"), strict=True))
            if (pack is None or row["pack"] == pack) and (where is None or row["where"] == where):
                yield row


def _layer_shim(layer, name):
    """What packbuild.names.build reads of a layer: its name, kind and columns as lists."""
    columns = {}
    for field, ftype in layer.fields.items():
        values = layer.column(field)
        columns[field] = values.tolist() if ftype == "str" else values
    return SimpleNamespace(name=name, kind=layer.kind, columns=columns)


def _row_facts(spec, columns, n):
    """(kind per row, rank per row) of a spec's layer, as packbuild.names.build gives them."""
    rank = index_names.rank_of(spec.rank, columns, n)
    kinds = index_names._row_kinds(spec, columns) or [spec.kind] * n
    return kinds, rank


def _geom(pack_dir, layer):
    folder = Path(pack_dir) / layer / "geom"
    return {p.name: np.load(p, allow_pickle=False) for p in folder.glob("*.npy")}


def specs_for(pack_name):
    """The name index specs a pack was built with (packbuild.name_specs.SPECS): its own, or the
    parks packs' shared ones (`usa-parks`, `can-parks-local` ...); () for a pack with no index."""
    from .name_specs import SPECS

    if pack_name in SPECS:
        return SPECS[pack_name]
    if pack_name.endswith(("-parks", "-parks-local")):
        return SPECS["parks"]
    return ()


def index_data(pack_dir, names_file, form=nc.KEYS_MULTI):
    """(NameData, prepared layers) of pack_dir's search index with every location name of the
    names table added, keyed with `form`."""

    pack = open_pack(pack_dir)
    specs = [s for s in specs_for(pack.name) if s.layer in pack]
    if not specs:
        raise KeyError(f"no name index spec for pack {pack.name!r}")
    shims = {s.layer: _layer_shim(pack[s.layer], s.layer) for s in specs}
    base = index_names.build(shims.values(), specs)
    built = json.loads((Path(pack_dir) / nc.NAMES_DIR / "names.json").read_text(encoding="utf-8"))
    if len(base.text) < built["entries"]:
        # the build indexed columns the pack does not keep (world-postal's `codes`,
        # packbuild.postal.INDEX_ONLY): rebuilt from the pack, the index would lose them
        raise ValueError(
            f"{pack.name}: its spec gives {len(base.text):,} entries from the pack's columns, its index "
            f"has {built['entries']:,}: the build indexed columns the pack lacks"
        )
    named = None if names_file is None else read_names(names_file, pack=pack.name, where=LOCATION)
    data, skipped = with_names(base, specs, shims, named, form)
    prepared = {
        name: SimpleNamespace(
            name=name,
            kind=pack[name].kind,
            count=len(pack[name]),
            ids=list(shims[name].columns["id"]),
            geom=_geom(pack_dir, name) if pack[name].kind == "polygon" else {},
        )
        for name in shims
    }
    return data, prepared, skipped


def with_names(base, specs, shims, named, form=nc.KEYS_MULTI):
    """(NameData, {layer: rows of `named` left out}): `base` (packbuild.names.build of the layers
    `shims` with `specs`) with the names-table rows `named` added (None: none)."""
    rows = {c: list(getattr(base, c)) for c in NAME_COLUMNS}
    # each name's language: the pack's own names take theirs from the names table's rows giving
    # their feature the same keys (as `more` rows); a names-table name its tag
    lang, more = [""] * len(rows["text"]), []
    facts, ids = {}, {}
    for spec in specs:
        cols = shims[spec.layer].columns
        n = len(cols["id"])
        facts[spec.layer] = _row_facts(spec, cols, n)
        ids[spec.layer] = {v: i for i, v in enumerate(cols["id"])}
    skipped = defaultdict(int)
    if named is not None:
        from placewise import _core

        # the pack's own names keep their kind and rank: a names-table name under the same keys
        # (world's abbreviation "PEI" against Wikidata's alias) adds nothing
        own = {
            (layer, row, k)
            for text, layer, row in zip(rows["text"], rows["layer"], rows["row"], strict=True)
            for k in _core.search_keys(form, text, False)
        }
        shown = set()
        for r in named:
            layer = r["layer"]
            row = ids.get(layer, {}).get(r["id"])
            kind, weight = _searched(r, shown)
            if row is None or kind is None or not r["text"]:
                skipped[layer] += 1
                continue
            if all((layer, row, k) in own for k in _core.search_keys(form, r["text"], False)):
                more.append((layer, row, r["text"], r["tag"]))
                continue
            kinds, rank = facts[layer]
            rows["text"].append(r["text"])
            rows["layer"].append(layer)
            rows["row"].append(row)
            rows["kind"].append(kinds[row])
            rows["rank"].append(float(rank[row]) * weight)
            rows["name_kind"].append(kind)
            lang.append(r["tag"])
    data = NameData(**rows, points=base.points, keys=form, lang=lang, more_langs=more)
    return data, dict(skipped)


def augment(pack_dir, names_file, out_dir, form=nc.KEYS_MULTI):
    """Write `<out_dir>/<pack dir name>/`: pack_dir with its search index rewritten (module
    docstring); returns its path."""
    pack_dir = Path(pack_dir)
    target = Path(out_dir) / pack_dir.name
    if target.exists():
        raise FileExistsError(f"{target} exists")
    name = open_pack(pack_dir).name
    # no search index (world-towns), or no location names to add (world-postal): linked as it is
    if not specs_for(name) or next(read_names(names_file, pack=name, where=LOCATION), None) is None:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(pack_dir, target, copy_function=os.link)
        lockfile.copy_inputs(pack_dir, target)  # rewriting its index reads no other raw input
        return target
    data, prepared, _ = index_data(pack_dir, names_file, form)
    plan = names_write.prepare(data, prepared)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(pack_dir, tmp, copy_function=os.link)  # nothing linked is written to below
    try:
        shutil.rmtree(tmp / nc.NAMES_DIR, ignore_errors=True)
        names_write.write(tmp / nc.NAMES_DIR, plan, _save, _write_json)
        manifest_path = tmp / "pack.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_path.unlink()  # a hard link to the original's: write a new file
        files = [rel for rel in _relative_files(tmp) if rel != "pack.json"]
        manifest["files"] = {rel: _file_entry(tmp / rel) for rel in files}
        _write_json(manifest_path, manifest)
        os.rename(tmp, target)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    lockfile.copy_inputs(pack_dir, target)  # rewriting its index reads no other raw input
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.searchnames", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("augment", help="rewrite a pack directory's search index with every name")
    a.add_argument("pack", type=Path)
    a.add_argument("--names", type=Path, help="names-<version>.tsv.gz (none: the spec's names only)")
    a.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    path = augment(args.pack, args.names, args.out)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
