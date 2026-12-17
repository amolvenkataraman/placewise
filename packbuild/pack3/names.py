"""Names tables as schema-3 sections (docs/pack-format.md, "Names tables"), from a names table file
(packbuild.localnames.ship.tables, `names-<version>.tsv.gz`).

A location pack's layers get `names/start` and `names/region` (per row) and the entries; a names
pack's get `names/fid` and `names/fid.fence` instead of the per-row sections. Indexes into the
manifest's `names` lists (tags, kinds, sources, regions) are pack-wide, so a pack's tables are
encoded together by one `Encoder`.
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

KINDS = ("official", "local", "alias", "transliteration", "former", "abbreviation")
FORMAT = 1
FENCE = 4096
OVERRIDE = "override"
# names the build computes, not a source's: the English fallback's romanisations
# (packbuild.localnames.english.fallback.PREFIX + scheme); the table cites them, the credits don't
COMPUTED_PREFIX = "romanized:"
DECISIONS_FILE = "decisions.json"


def add_location(manifest, sections, layers, ids, names):
    """Add a location pack's names tables to its `sections` and `manifest`: `names` as
    packbuild.pack3.convert.Converter's, `layers` the pack's layers in order, `ids` theirs in the
    new row order."""
    tables, policy, decisions = names
    if unknown := sorted(set(tables) - set(layers)):
        raise ValueError(f"names for layer(s) the pack lacks: {', '.join(unknown)}")
    enc = Encoder()
    named = [layer for layer in layers if layer in tables]
    for layer in named:
        enc.add(layer, tables[layer])
    for layer in named:
        for rel, data in enc.location(ids[layer], tables[layer]).items():
            sections[f"{layer}/{rel}"] = data
    languages, meta = enc.manifest(policy, decisions)
    if meta["layers"]:
        sources = [*manifest.get("sources", []), *attributed(meta["sources"])]
        manifest["sources"] = list(dict.fromkeys(sources))
        manifest["languages"] = languages
        manifest["names"] = meta


def read(path, packs=None, where=None):
    """{pack: {layer: {id: (region, [(tag, text, kind, source)])}}} from a names table file, only
    `packs` (None: every pack) and entries going `where` ("location", "names"; None: both)."""
    from packbuild.localnames.ship.tables import read_table

    out = defaultdict(lambda: defaultdict(dict))
    for (pack, layer, ident), region, entries in read_table(path):
        if packs is not None and pack not in packs:
            continue
        kept = [(t, x, k, s) for t, x, k, s, w in entries if where is None or w == where]
        if kept:
            out[pack][layer][ident] = (region, kept)
    return out


def decisions(path, pack):
    """{decision: status} the table's curated rows cite for `pack` (decisions.json beside it)."""
    found = Path(path).parent / DECISIONS_FILE
    if not found.is_file():
        return {}
    return dict(json.loads(found.read_text(encoding="utf-8")).get("decisions", {}).get(pack, {}))


def attributed(sources):
    """The registry sources among names sources (not `override`, `pack:*` or `romanized:*`)."""
    return sorted({s for s in sources if s != OVERRIDE and not s.startswith(("pack:", COMPUTED_PREFIX))})


class Encoder:
    """Encodes one pack's names tables: `add` every layer's entries first (so the pack-wide lists
    are known), then `location` or `keyed` per layer, then `manifest`."""

    def __init__(self):
        self.tags, self.sources, self.regions = set(), set(), {""}
        self.counts = defaultdict(int)
        self.layer_entries = {}

    def add(self, layer, table):
        n = 0
        for region, entries in table.values():
            self.regions.add(region)
            for tag, _text, kind, source in entries:
                if kind not in KINDS:
                    raise ValueError(f"layer {layer}: unknown name kind {kind!r}")
                self.tags.add(tag)
                self.sources.add(source)
                self.counts[tag] += 1
                n += 1
        self.layer_entries[layer] = self.layer_entries.get(layer, 0) + n

    def _lists(self):
        if not hasattr(self, "_tag_list"):
            self._tag_list = sorted(self.tags)
            self._source_list = sorted(self.sources)
            self._region_list = ["", *sorted(self.regions - {""})]
            if len(self._tag_list) >= 1 << 16 or len(self._region_list) >= 1 << 16:
                raise ValueError("more than 65,535 tags or regions in one pack")
            if len(self._source_list) >= 1 << 8:
                raise ValueError("more than 255 names sources in one pack")
            self._tag = {t: i for i, t in enumerate(self._tag_list)}
            self._source = {s: i for i, s in enumerate(self._source_list)}
            self._region = {r: i for i, r in enumerate(self._region_list)}
        return self

    def _entries(self, per_feature):
        """tag, text, kind, source arrays and the strings blob of entries listed feature by
        feature (each feature's in its own order)."""
        self._lists()
        tag, text, kind, source = [], [], [], []
        blob, at = bytearray(b"\0"), {}
        for entries in per_feature:
            for t, x, k, s in entries:
                b = x.encode("utf-8")
                if not b or b"\0" in b:
                    raise ValueError(f"a name is empty or holds NUL: {x!r}")
                off = at.get(x)
                if off is None:
                    off = at[x] = len(blob)
                    blob.extend(b)
                    blob.append(0)
                tag.append(self._tag[t])
                text.append(off)
                kind.append(KINDS.index(k))
                source.append(self._source[s])
        if len(blob) >= 1 << 32:
            raise ValueError("names strings past 4 GiB")
        return {
            "names/tag": np.array(tag, dtype="<u2"),
            "names/text": np.array(text, dtype="<u4"),
            "names/kind": np.array(kind, dtype="<u1"),
            "names/source": np.array(source, dtype="<u1"),
            "names/strings": bytes(blob),
        }

    def location(self, ids, table):
        """A location layer's sections: `ids` in the pack's row order, `table` {id: (region,
        entries)} (rows without entries get none, and region "")."""
        self._lists()
        per, start, region = [], [0], []
        for ident in ids:
            rgn, entries = table.get(ident, ("", []))
            per.append(entries)
            start.append(start[-1] + len(entries))
            region.append(self._region[rgn] if entries else 0)
        out = self._entries(per)
        out["names/start"] = np.array(start, dtype="<u4")
        out["names/region"] = np.array(region, dtype="<u2")
        return out

    def keyed(self, table, fid_of):
        """A names pack's sections for one target layer: `table` {id: (region, entries)},
        `fid_of(ids)` their fids. Features ascending by fid, each feature's entries a run."""
        ids = sorted(table)
        fids = fid_of(ids)
        if len(np.unique(fids)) != len(ids):
            raise ValueError("two features' fids collide")
        order = np.argsort(fids, kind="stable")
        per = [table[ids[i]][1] for i in order.tolist()]
        out = self._entries(per)
        fid = np.repeat(fids[order], [len(e) for e in per]).astype("<u8")
        out["names/fid"] = fid
        out["names/fid.fence"] = fid[::FENCE].copy()
        return out

    def manifest(self, policy, decisions=None):
        """(languages, names) of the manifest. `policy` {region: [tags]} (the language policy):
        each region's list and each subdivision's country's."""
        self._lists()
        want = set()
        for r in self._region_list:
            if r:
                want.add(r)
                want.add(r.split("-")[0])
        names = {
            "format": FORMAT,
            "tags": self._tag_list,
            "kinds": list(KINDS),
            "sources": self._source_list,
            "regions": self._region_list,
            "policy": {r: list(policy[r]) for r in sorted(want) if r in policy},
            "layers": {k: {"entries": v} for k, v in self.layer_entries.items()},
            "decisions": dict(sorted((decisions or {}).items())),
        }
        return {t: self.counts[t] for t in self._tag_list}, names


def policy():
    """The language policy {ISO 3166-1 or 3166-2 code: [tags]} (placewise-data datasets/languages)."""
    from packbuild import datasets
    from packbuild.localnames.pipeline import language_policy

    folder = datasets.path("languages")
    if not (folder / "world.json").is_file():
        raise ValueError(f"no language policy at {folder}: names tables carry it (set $PACKBUILD_DATASETS)")
    return language_policy(folder)[0]
