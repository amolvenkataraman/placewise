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
(`names_pack_sections`), which the search crate attaches to its target's index.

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
# a names pack's index entry in raw bytes beside its key's UTF-8: layer 2, fid 8, kind 1, rank 4,
# name kind 1, its language set 2 and script 1 (the sets themselves are few), and the key's
# offset and start 4 each; plus its target row (ROW_BYTES)
INDEX_ENTRY_BYTES = 27
# `search/row` is u2 when every target layer a names pack's entries are on has fewer rows than
# this, else u4 (docs/pack-format.md, "The target's row")
ROW_U2_LIMIT = 1 << 16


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
    if names_file is not None:
        from placewise import _core

        # the pack's own names keep their kind and rank: a names-table name under the same keys
        # (world's abbreviation "PEI" against Wikidata's alias) adds nothing
        own = {
            (layer, row, k)
            for text, layer, row in zip(rows["text"], rows["layer"], rows["row"], strict=True)
            for k in _core.search_keys(form, text, False)
        }
        shown = set()
        for r in read_names(names_file, pack=pack.name, where=LOCATION):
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
    return data, prepared, dict(skipped)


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


# --- names packs -----------------------------------------------------------------------------------


class Target:
    """A names pack's target as its search index reads it: the pack, and the kind and rank of each
    row and the row of each id, per layer its spec indexes. Read once, so many names packs (or
    the planner's measurements, packbuild.localnames.ship.measure) can share it.

    `pw`: the target as published (its `.pw`), whose rows the names pack's `search/row` gives
    (schema 3 orders a layer's rows its own way); `rows` is then `<name>-<version>` of it, and
    `pw_rows` and `pw_count` each layer's {id: row} and row count in it. Without it the names pack
    has no `search/row` and readers join on `fid`."""

    def __init__(self, target_dir, pw=None):
        pack = open_pack(target_dir)
        self.name = pack.name
        self.layers = {}  # layer -> ((kinds, rank), {id: row})
        for spec in specs_for(pack.name):
            if spec.layer in pack:
                shim = _layer_shim(pack[spec.layer], spec.layer)
                n = len(shim.columns["id"])
                ids = {v: i for i, v in enumerate(shim.columns["id"])}
                self.layers[spec.layer] = (_row_facts(spec, shim.columns, n), ids)
        self.rows, self.pw_rows, self.pw_count = None, {}, {}
        if pw is not None:
            from placewise import _core

            published = _core.Pack(str(pw))
            if published.name != self.name:
                raise ValueError(f"{pw} is {published.name}, not {self.name}")
            self.rows = f"{published.name}-{published.version}"
            for layer in self.layers:
                ids = published.ids(layer)
                self.pw_rows[layer] = {v: i for i, v in enumerate(ids)}
                self.pw_count[layer] = len(ids)


def names_pack_sections(target_dir, rows, form=nc.KEYS_MULTI, counts=None):
    """(manifest `search` object, {section name: array or bytes}) of a names pack's search index:
    every name of `rows` (names-table rows of features of the pack at `target_dir`, any `where`),
    keyed with `form`, each entry naming its feature by `fid` (docs/search.md, "Names packs"). Its
    layers are the target's; kinds and ranks are the target's spec's for each row. Rows whose
    feature or layer the target's index lacks are left out. Sections are named `search/...`, as
    packbuild.pack3 names a location pack's, for placewise._core.write_pw. `target_dir` may be a
    `Target` read already. `counts`, a dict, receives about how many raw bytes each feature's names
    in each tag add to the index, {(layer, id, tag): bytes}: per key of the feature, an entry's
    columns and the key (INDEX_ENTRY_BYTES and its UTF-8), shared equally among the tags whose
    names give that key. With the target as published (`Target(..., pw=)`), each entry also gives
    its row there (`search/row`, u2 or u4 by `_row_bytes`) and the manifest `rows` names that pack
    and version, so readers of that very target skip the fid join."""
    from placewise import _core

    target = target_dir if isinstance(target_dir, Target) else Target(target_dir)
    entries = defaultdict(list)  # key -> [(layer, fid, kind, rank, name_kind)]
    shown = set()
    keyed = defaultdict(lambda: defaultdict(set))  # (layer, id) -> key -> the tags giving it
    entry_tags = defaultdict(set)  # (key, layer, fid) -> the tags giving it: the entry's languages
    for r in rows:
        layer = r["layer"]
        if layer not in target.layers:
            continue
        (kinds, rank), ids = target.layers[layer]
        row = ids.get(r["id"])
        kind, weight = _searched(r, shown)
        if row is None or kind is None:
            continue
        pw_row = target.pw_rows[layer].get(r["id"]) if target.rows else -1
        if pw_row is None:
            raise ValueError(f"{target.rows} has no {layer} row with id {r['id']!r}")
        for k in _core.search_keys(form, r["text"], False):
            fid = _fid(r["id"])
            entries[k].append((layer, fid, kinds[row], float(rank[row]) * weight, kind, pw_row))
            if r["tag"]:
                entry_tags[(k, layer, fid)].add(r["tag"])
            keyed[(layer, r["id"])][k].add(r["tag"])
    used = sorted({e[0] for es in entries.values() for e in es})
    row_bytes = _row_bytes(target, used)
    if counts is not None:
        for (layer, ident), keys in keyed.items():
            for k, tags in keys.items():
                cost = (INDEX_ENTRY_BYTES + row_bytes + len(k.encode("utf-8"))) / len(tags)
                for tag in tags:
                    counts[(layer, ident, tag)] = counts.get((layer, ident, tag), 0) + cost
    layers = used
    layer_code = {name: i for i, name in enumerate(layers)}
    kind_code = {k: i for i, k in enumerate(nc.PLACE_KINDS)}
    name_kind_code = {k: i for i, k in enumerate(nc.NAME_KINDS)}
    keys, cols = [], {"layer": [], "fid": [], "kind": [], "rank": [], "name_kind": [], "row": []}
    starts = [0]
    langs, scripts = [], []
    for key in sorted(entries, key=lambda k: k.encode("utf-8")):
        # one entry per (key, feature): the best name kind, then the highest rank
        best = {}
        for layer, fid, kind, rank, nk, pw_row in entries[key]:
            cand = (name_kind_code[nk], -rank, layer_code[layer], fid, kind, pw_row)
            f = (layer, fid)
            if f not in best or cand < best[f]:
                best[f] = cand
        ordered = sorted(best.values(), key=lambda c: (c[1], c[2], c[3]))
        keys.append(key.encode("utf-8"))
        for nk, neg_rank, layer, fid, kind, pw_row in ordered:
            cols["layer"].append(layer)
            cols["fid"].append(fid)
            cols["kind"].append(kind_code[kind])
            cols["rank"].append(-neg_rank)
            cols["name_kind"].append(nk)
            cols["row"].append(pw_row)
            langs.append(entry_tags.get((key, layers[layer], fid)) or {nc.UND})
        scripts.extend([_core.text_script(key)] * len(ordered))
        starts.append(len(cols["fid"]))
    offsets = np.zeros(len(keys) + 1, dtype=np.int32)
    np.cumsum([len(k) for k in keys], out=offsets[1:])
    meta = {
        "format": nc.NAMES_FORMAT,
        "keys": form,
        "layers": layers,
        "kinds": list(nc.PLACE_KINDS),
        "name_kinds": list(nc.NAME_KINDS),
        "entries": len(cols["fid"]),
        "names": len(keys),
        "codes": 0,
        "target": target.name,
    }
    sections = {
        "search/name_keys": b"".join(keys),
        "search/name_keys.idx": offsets,
        "search/name_start": np.asarray(starts, dtype=np.int32),
        "search/code_keys": b"",
        "search/code_keys.idx": np.zeros(1, dtype=np.int32),
        "search/code_start": np.asarray([len(cols["fid"])], dtype=np.int32),
        "search/layer": np.asarray(cols["layer"], dtype=np.uint16),
        "search/fid": np.asarray(cols["fid"], dtype=np.uint64),
        "search/kind": np.asarray(cols["kind"], dtype=np.uint8),
        "search/rank": np.asarray(cols["rank"], dtype=np.float32),
        "search/name_kind": np.asarray(cols["name_kind"], dtype=np.uint8),
    }
    lang_meta, lang_arrays = names_write.lang_sections(langs, scripts)
    meta.update(lang_meta)
    sections.update({f"search/{stem}": array for stem, array in lang_arrays.items()})
    if target.rows:
        meta["rows"] = target.rows
        sections["search/row"] = np.asarray(cols["row"], dtype=np.uint16 if row_bytes == 2 else np.uint32)
    return meta, sections


def _row_bytes(target, layers):
    """Bytes per `search/row` entry: 2 when every one of `layers` of the published target has
    fewer than ROW_U2_LIMIT rows, else 4; 0 without a published target (no rows)."""
    if not target.rows:
        return 0
    return 2 if all(target.pw_count[layer] < ROW_U2_LIMIT for layer in layers) else 4


def _fid(ident):
    import hashlib

    return int.from_bytes(hashlib.sha256(ident.encode("utf-8")).digest()[:8], "big")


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
