"""A published pack with its names as today's build gives them, for a trial without the raw sources:

    python -m packbuild.repack PACK.pw... --out DIR [--version V]

A release builds its packs from the raw archive. Here a pack's own names are read, and the rules that
need nothing else are applied again: a source's "no name" is no name and letters lost to a wrong
encoding are read back (clean_names, every layer), and a city is shown by its name, not a title
(localnames.ship.titles, the world pack's names tables, which are the candidates already ranked). In the
world pack, states labelled as one another trade their labels, ids included (state_names). The search
index is built again from all that, with the disputed areas (name_specs.WORLD). Outlines and every other
section keep their bytes."""

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from placewise.packs import open_pack
from placewise.packs._names import write as names_write

from . import names as index_names
from . import searchnames, state_names
from .clean_names import real
from .layer import LayerData
from .localnames import features as feat
from .localnames.ship.titles import plain
from .pack3.convert import fids, section_list
from .pack3.names import KINDS, Encoder

GROUPS = {("world", "cities"): feat.CITY}  # the layers titles.py is about
SEARCH = "search/"
NAME = "name"


def retitled(group, entries):
    """`entries` [(tag, text, kind, source)] of one feature, in the pack's order, by titles.plain: the
    bare name takes the title's place, a tag's display names stay before its others."""
    new = plain(group, [[*e, False] for e in entries])
    if len(new) == len(entries) and all(tuple(a[:4]) == b for a, b in zip(new, entries, strict=True)):
        return entries
    seen, out = set(), []
    for tag, text, kind, source, _ in sorted(new, key=lambda c: (c[0], c[2] not in ("official", "local"))):
        if (tag, text) not in seen:
            seen.add((tag, text))
            out.append((tag, text, kind, source))
    return out


class Pack:
    def __init__(self, path):
        from placewise import _core

        self.path, self.pack, self.core = Path(path), open_pack(Path(path)), _core.Pack(str(path))
        manifest = self.core.manifest
        self.manifest = json.loads(manifest) if isinstance(manifest, str) else dict(manifest)
        self.names = self.manifest.get("names", {})
        self.replaced, self.changed = {}, 0
        self.columns = {}  # layer -> {name column: its new values}

    def _raw(self, name, dtype):
        return np.frombuffer(bytes(self.core.section(name)), dtype=dtype)

    def clean(self):
        """Every name column by clean_names.real."""
        for layer in self.pack:
            strings, offsets = None, {"": 0}
            for field in layer.fields:
                if (field != NAME and not field.startswith(f"{NAME}_")) or layer.fields[field] != "str":
                    continue
                old = layer.column(field).tolist()
                new = [real(text) if text else text for text in old]
                rows = [i for i, (a, b) in enumerate(zip(old, new, strict=True)) if a.strip() != b]
                if not rows:
                    continue
                strings = strings or bytearray(self.core.section(f"{layer.name}/strings"))
                at = self._raw(f"{layer.name}/col/{field}", "<u4").copy()
                for i in rows:
                    if new[i] not in offsets:
                        offsets[new[i]] = len(strings)
                        strings.extend(new[i].encode("utf-8") + b"\0")
                    at[i] = offsets[new[i]]
                    old[i] = new[i]
                self.changed += len(rows)
                self.columns.setdefault(layer.name, {})[field] = old
                self.replaced[f"{layer.name}/col/{field}"] = at
                self.replaced[f"{layer.name}/strings"] = bytes(strings)

    def ids(self, layer):
        """A layer's ids, as `relabel` left them."""
        return self.columns.get(layer, {}).get("id") or self.pack[layer].column("id").tolist()

    def relabel(self):
        """The states Natural Earth labels as one another (state_names), in the world pack."""
        if "admin1" not in self.pack or "cities" not in self.pack:
            return
        a, c = self.pack["admin1"], self.pack["cities"]
        admin1 = LayerData(
            a.name, a.kind, {f: a.column(f).tolist() for f in ("id", "country", *state_names.LABEL[1:])},
            a.sources, features=[a.feature(i) for i in range(len(a))],
        )  # fmt: skip
        cities = SimpleNamespace(
            lat=c.lat,
            lon=c.lon,
            columns={f: c.column(f).tolist() for f in ("country", "admin1", "admin1_name")},
        )
        new, moves = state_names.relabel(admin1, state_names.read_witness(admin1, cities))
        ids = np.array(new.columns["id"], dtype=object)
        row = {ident: r for r, ident in enumerate(a.column("id").tolist())}
        take = np.array([row[ident] for ident in ids])
        for field in state_names.LABEL:
            at = self._raw(f"admin1/col/{field}", "<u4")
            self.replaced[f"admin1/col/{field}"] = at[take]
            self.columns.setdefault("admin1", {})[field] = new.columns[field]
        fid = fids(ids.tolist())
        self.replaced["admin1/fid"] = fid.astype("<u8")
        self.replaced["admin1/fid.order"] = np.argsort(fid, kind="stable").astype("<u4")
        self.changed += len(moves)
        print(f"states relabelled: {moves}")

    def table(self, layer):
        """{id: (region, [(tag, text, kind, source)])} of a layer's names tables."""
        at = {k: self._raw(f"{layer}/names/{k}", d).tolist() for k, d in (
            ("start", "<u4"), ("region", "<u2"), ("tag", "<u2"), ("text", "<u4"), ("kind", "<u1"),
            ("source", "<u1"))}  # fmt: skip
        blob, found = bytes(self.core.section(f"{layer}/names/strings")), {}
        tags, sources, regions = self.names["tags"], self.names["sources"], self.names["regions"]
        out = {}
        for row, ident in enumerate(self.ids(layer)):
            entries = []
            for j in range(at["start"][row], at["start"][row + 1]):
                o = at["text"][j]
                if o not in found:
                    found[o] = blob[o : blob.index(b"\0", o)].decode("utf-8")
                entries.append((tags[at["tag"][j]], found[o], KINDS[at["kind"][j]], sources[at["source"][j]]))
            if entries:
                out[ident] = (regions[at["region"][row]], entries)
        return out

    def tables(self):
        """Every layer's names tables with the rules applied, encoded into `replaced`; returns them."""
        tables = {}
        for layer in self.names.get("layers", ()):
            table, group = self.table(layer), GROUPS.get((self.pack.name, layer), "")
            for ident, (region, entries) in table.items():
                new = retitled(group, entries)
                self.changed += new is not entries
                table[ident] = (region, new)
            tables[layer] = table
        if not tables:
            return tables
        enc = Encoder()
        for layer, table in tables.items():
            enc.add(layer, table)
        for layer, table in tables.items():
            for rel, data in enc.location(self.ids(layer), table).items():
                self.replaced[f"{layer}/{rel}"] = data
        self.manifest["languages"], self.manifest["names"] = enc.manifest(
            self.names["policy"], self.names["decisions"]
        )
        return tables

    def specs(self):
        """How the pack's layers are indexed: name_specs', or an admin 2 pack's own."""
        from .admin2.packs import LAYER, name_spec

        found = [s for s in searchnames.specs_for(self.pack.name) if s.layer in self.pack]
        if not found and LAYER in self.pack:
            layer = self.pack[LAYER]
            found = [name_spec(SimpleNamespace(name=LAYER, columns=dict.fromkeys(layer.fields)))]
        if not found:
            raise ValueError(f"{self.pack.name}: no rule for its search index")
        return found

    def search(self, tables):
        """The search index over the pack's columns and `tables`, into `replaced`."""
        specs = self.specs()
        shims = {s.layer: searchnames._layer_shim(self.pack[s.layer], s.layer) for s in specs}
        for layer, columns in self.columns.items():
            shims[layer].columns.update(columns)
        if "worldviews" in shims and "aliases" not in shims["worldviews"].columns:
            _name_areas(shims)
        base = index_names.build(shims.values(), specs)
        named = (
            {"layer": layer, "id": ident, "tag": tag, "text": text, "kind": kind}
            for layer, table in tables.items()
            for ident, (_, entries) in table.items()
            for tag, text, kind, _ in entries
        )
        data, _ = searchnames.with_names(base, specs, shims, named)
        plan = names_write.prepare(data, {n: self._prepared(n, s) for n, s in shims.items()})
        out = {"name_keys": plan.names.blob, "code_keys": plan.codes.blob}
        for prefix, keys in (("name", plan.names), ("code", plan.codes)):
            out[f"{prefix}_keys.idx"], out[f"{prefix}_start"] = keys.offsets, keys.start
        out |= plan.entries | {
            k.removesuffix(".npy").removesuffix(".bin"): v for k, v in plan.trigrams.items()
        }
        out |= {f"{sub}/{layer}": v for (sub, layer), v in plan.per_layer.items()}
        self.replaced.update({SEARCH + k: v for k, v in out.items()})
        self.manifest["search"] = plan.meta

    def _prepared(self, name, shim):
        layer, geom = self.pack[name], {}
        if layer.kind == "polygon":
            prefix = f"{name}/geom/"
            geom = {
                n.removeprefix(prefix) + ".npy": np.asarray(layer._array(n.removeprefix(f"{name}/")))
                for n, *_ in self.core.sections() if n.startswith(prefix)
            }  # fmt: skip
        return SimpleNamespace(
            name=name, kind=layer.kind, count=len(layer), ids=list(shim.columns["id"]), geom=geom
        )

    def write(self, out, version=None, level=19):
        from placewise import _core

        self.manifest["version"] = version or self.manifest["version"]
        fresh = {s[0]: s for s in section_list(self.replaced)}
        rows = []
        for name, code, _, shape, *_ in self.core.sections():
            if name == "manifest" or name.startswith(("dict/", SEARCH)) or "/edges/" in name:
                continue  # the writer's own, and the old index
            if name not in fresh:
                rows.append((name, code, list(shape), bytes(self.core.section(name))))
        text = json.dumps(self.manifest, ensure_ascii=False, separators=(",", ":"))
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        _core.write_pw(text, [*rows, *fresh.values()], str(out), level=level, threads=1, dictionaries=True)
        return out


def _name_areas(shims):
    """The columns a pack of before the disputed areas were searched lacks (packbuild.world)."""
    from . import world

    areas, countries = shims["worldviews"], shims["countries"]
    areas.types = {}
    areas.columns["aliases"] = [""] * len(areas.columns["id"])
    world.area_names(areas)
    world.same_as_units(areas, countries)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.repack")
    parser.add_argument("packs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--version")
    parser.add_argument("--level", type=int, default=19, help="zstd level (default 19)")
    args = parser.parse_args(argv)
    for path in args.packs:
        pack = Pack(path)
        version = args.version or pack.manifest["version"]
        pack.clean()
        pack.relabel()
        pack.search(pack.tables())
        out = pack.write(args.out / f"{pack.pack.name}-{version}.pw", version, args.level)
        print(f"{out}: {pack.changed:,} names or places changed, {out.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
