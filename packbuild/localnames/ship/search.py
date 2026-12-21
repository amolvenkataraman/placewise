"""A names pack's search index (docs/search.md, "Names packs"): every name of the pack, keyed with
the multilingual key form, each entry naming its feature by `fid`, which the search crate attaches
to its target's index. Its names-table rows, kinds and ranks are read as packbuild.searchnames reads
a location pack's.
"""

import hashlib
from collections import defaultdict

import numpy as np

from packbuild.searchnames import _layer_shim, _row_facts, _searched, specs_for
from placewise.constants import names as nc
from placewise.packs import open_pack
from placewise.packs._names import write as names_write

# a names pack's index entry in raw bytes beside its key's UTF-8: layer 2, fid 8, kind 1, rank 4,
# name kind 1, its language set 2 and script 1 (the sets themselves are few), and the key's
# offset and start 4 each; plus its target row (ROW_BYTES)
INDEX_ENTRY_BYTES = 27
# `search/row` is u2 when every target layer a names pack's entries are on has fewer rows than
# this, else u4 (docs/pack-format.md, "The target's row")
ROW_U2_LIMIT = 1 << 16


class Target:
    """A names pack's target as its search index reads it: the pack, and the kind and rank of each
    row and the row of each id, per layer its spec indexes. Read once, so many names packs (or
    the planner's measurements, packbuild.localnames.ship.measure) can share it.

    `pw`: the target as published (its `.pw`), whose rows the names pack's `search/row` gives
    (schema 3 orders a layer's rows its own way); `rows` is then `<name>-<version>` of it,
    `pw_rows` and `pw_count` each layer's {id: row} and row count in it, and `fid_sha256` each
    layer's `<layer>/fid` section hash there (hex), which names the target by content. Without it
    the names pack has no `search/row` and readers join on `fid`."""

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
        self.rows, self.pw_rows, self.pw_count, self.fid_sha256 = None, {}, {}, {}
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
                # the section's raw bytes, whose SHA-256 its directory records (the same once
                # inflated), so a reader compares it without reading the column
                fid = published.section(f"{layer}/fid")
                if fid is not None:
                    self.fid_sha256[layer] = hashlib.sha256(fid).hexdigest()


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
    its row there (`search/row`, u2 or u4 by `_row_bytes`), and the manifest names that target by
    content (`rows_fid_sha256`, the hash of each of `layers`' `<layer>/fid` section) and, for
    readers that predate that, by name and version (`rows`), so readers of that very target skip
    the fid join. Each entry's languages are the tags of every row giving its feature its key
    (docs/pack-format.md, "Each entry's languages and script")."""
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
            fid = fid_of(r["id"])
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
        if all(layer in target.fid_sha256 for layer in layers):
            meta["rows_fid_sha256"] = {layer: target.fid_sha256[layer] for layer in layers}
        sections["search/row"] = np.asarray(cols["row"], dtype=np.uint16 if row_bytes == 2 else np.uint32)
    return meta, sections


def _row_bytes(target, layers):
    """Bytes per `search/row` entry: 2 when every one of `layers` of the published target has
    fewer than ROW_U2_LIMIT rows, else 4; 0 without a published target (no rows)."""
    if not target.rows:
        return 0
    return 2 if all(target.pw_count[layer] < ROW_U2_LIMIT for layer in layers) else 4


def fid_of(ident):
    """A feature's stable id from its `id` (docs/pack-format.md, "Stable feature ids")."""
    return int.from_bytes(hashlib.sha256(ident.encode("utf-8")).digest()[:8], "big")
