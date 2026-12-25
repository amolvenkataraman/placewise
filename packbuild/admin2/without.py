"""Published packs again without some countries' admin 2 units, when a source may no longer be used:

    python -m packbuild.admin2.without PACK.pw... (--countries HUN KAZ | --held) --out DIR \\
        --inputs build-manifest.json [--version V]

`--countries` takes every admin 2 unit of the countries. `--held` takes COD-AB's units of each country
the licence gate refuses or holds (`candidates.COD_REFUSED`, `COD_HELD`), so the list is in one place;
units the same country has from another source stay. A pack with nothing to remove is skipped, and one
with nothing left is not written: it leaves the release.

`packs.py` assembles a pack from the raw archive. This needs only the published pack and says so in
its inputs record. The result is what assembling without those countries gives (the tests compare the
two): the other units keep their ids, names, outlines and order, and the search index and the names
tables keep their entries. A name column or `source` column only the removed units needed goes, as
does the pack's claim to cover the countries. Only the `admin2` layer loses rows: a pack whose other
layers hold a named country is reported, for a person to decide.

`<out>/<name>-<version>` is the pack directory, `<out>/pw/<name>-<version>.pw` the file. The inputs
record is that of `--inputs` (a release's build-manifest.json) without the removed countries' files
and parts, with the pack it was made from and what was left out.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA3
from placewise.constants.naming import ADMIN2_LAYER as LAYER
from placewise.packs import NameData

from .. import lockfile
from ..archive import digest
from ..layer import LayerData, write_pack
from ..pack3.convert import convert
from ..repack import Pack
from . import candidates as cand

ALPHA3 = {c.alpha2: a3 for a3, c in BY_ALPHA3.items()}
# what write_pack and convert say themselves
_OWN = ("schema", "name", "version", "created", "sources", "layers", "search", "converted_from",
        "languages", "names")  # fmt: skip
_FILE_COUNTRY = re.compile(r"([a-z]{3})(?:_adm\d+)?/")  # "gnq_adm2/...", "bra/...": one country's file
COD_AB = "ocha-cod-ab"
HELD = frozenset((*cand.COD_REFUSED, *cand.COD_HELD))
_NAME_COLUMN = re.compile(r"name_\w+")


class NothingLeftError(ValueError):
    """The pack has no unit to remove, or would have none left."""


def _order(layer):
    """The layer's rows in priority order (a schema-3 file stores them in spatial order)."""
    if not layer.meta.get("priority"):
        return np.arange(len(layer))
    return np.argsort(np.asarray(layer._array("priority")), kind="stable")


def _leaving(layer, drop, source):
    """True per row for an admin 2 unit of `drop`, from `source` (None: from any)."""
    leaving = np.array([c in drop for c in layer.column("country").tolist()], dtype=bool)
    if source is None:
        return leaving
    if "source" not in layer.fields:
        return leaving & (tuple(layer.sources) == (source,))
    return leaving & np.array([s == source for s in layer.column("source").tolist()], dtype=bool)


def _kept(layer, drop, source):
    """The rows of `layer` to keep, in priority order."""
    rows = _order(layer)
    return rows if layer.name != LAYER else rows[~_leaving(layer, drop, source)[rows]]


def _layer_data(layer, rows):
    """`layer`'s rows as write_pack takes them."""
    columns = {f: layer.column(f)[rows].tolist() for f in layer.fields}
    sources = layer.sources
    if len(rows) < len(layer):
        for f in [f for f in columns if _NAME_COLUMN.fullmatch(f) and not any(columns[f])]:
            del columns[f]
        if "source" in columns:
            used, before = set(columns["source"]), set(layer.column("source").tolist())
            # one no row ever cited (GeoNames, of the towns' links) isn't known to be unused: it stays
            sources = tuple(s for s in sources if s in used or s not in before)
            if len(sources) == 1:  # the layer's, not each row's
                del columns["source"]
    types = {f: layer.fields[f] for f in columns}
    nulls = {f: n for f, n in layer.nulls.items() if f in columns}
    if layer.kind == "point":
        geometry = {"lat": layer.lat[rows], "lon": layer.lon[rows]}
    else:
        geometry = {
            "features": [layer.feature(int(r)) for r in rows],
            "cell_deg": layer.meta["grid"]["cell_deg"],
        }
    return LayerData(layer.name, layer.kind, columns, sources, types=types, nulls=nulls, **geometry)


def _index(pack, rows):
    """The stored search index's entries of the kept rows, as names to index again: a key is its own
    key, so each entry comes out as it went in."""
    meta = pack.manifest.get("search")
    if meta is None:
        return None
    if meta.get("keys") or any(name.startswith("search/lang") for name, *_ in pack.core.sections()):
        raise ValueError(f"{pack.pack.name}: a search index with languages is built again, not copied")
    code = "<u1" if len(meta["layers"]) <= 256 else "<u2"
    dtypes = {"layer": code, "row": "<i4", "kind": "<u1", "rank": "<f4", "name_kind": "<u1"}
    entries = {k: pack._raw(f"search/{k}", d) for k, d in dtypes.items()}
    texts = [*_keys(pack, "name"), *_keys(pack, "code")]
    if len(texts) != meta["entries"]:
        raise ValueError(f"{pack.pack.name}: {len(texts)} keys for {meta['entries']} search entries")
    new = {name: {int(r): i for i, r in enumerate(kept)} for name, kept in rows.items()}
    out = []
    for i, text in enumerate(texts):
        layer = meta["layers"][entries["layer"][i]]
        row = new[layer].get(int(entries["row"][i]))
        if row is not None:
            kind, name_kind = meta["kinds"][entries["kind"][i]], meta["name_kinds"][entries["name_kind"][i]]
            out.append((text, layer, row, kind, float(entries["rank"][i]), name_kind))
    out.sort(key=lambda e: meta["layers"].index(e[1]))  # the layers' order in the index
    return NameData.from_rows(out)


def _keys(pack, table):
    """The key of each entry of the index's name or code table, in entry order."""
    blob = bytes(pack.core.section(f"search/{table}_keys"))
    at = pack._raw(f"search/{table}_keys.idx", "<u4").tolist()
    start = pack._raw(f"search/{table}_start", "<u4").tolist()
    out = []
    for i in range(len(at) - 1):
        out += [blob[at[i] : at[i + 1]].decode("utf-8")] * (start[i + 1] - start[i])
    return out


def _names(pack, layers):
    """convert's `names` of the kept rows: the published tables, or None for a pack without any."""
    if not pack.names:
        return None
    kept = {layer.name: set(layer.columns["id"]) for layer in layers}
    tables = {
        name: {i: e for i, e in pack.table(name).items() if i in kept[name]} for name in pack.names["layers"]
    }
    return (tables, pack.names["policy"], pack.names["decisions"]) if any(tables.values()) else None


def _about(pack, layers, drop):
    """The manifest's own fields without the countries that leave."""
    m = pack.manifest
    left = {c for layer in layers for c in layer.columns.get("country", ())}
    gone = {c for c in drop if c not in left}
    sources = {s for layer in layers for s in layer.sources}
    caveats = {}
    for source in m.get("caveats", {}):
        if source in sources:
            caveats.update(cand.caveats(source, [ALPHA3[c] for c in left]))
    about = {}
    for key, value in m.items():  # in the manifest's own order: the pack assembled anew has it too
        if key == "covers":
            about[key] = [c for c in value if c not in gone]
        elif key in ("municipal", "states"):  # what each country's borders come from
            about[key] = {c: v for c, v in value.items() if c not in gone}
        elif key == "caveats":
            about |= {key: dict(sorted(caveats.items()))} if caveats else {}
        elif key not in _OWN:
            about[key] = value
    return about


def _inputs(inputs, pack, layers, drop, only):
    """The pack's inputs in a build manifest's list, less what only the removed countries took; the
    parts are the countries the admin 2 layer still has from a file of many. `only`: the source the
    units left from (None: any), so another source's file of a removed country stays."""
    gone = {ALPHA3[c] for c in drop}
    units = next(layer for layer in layers if layer.name == LAYER)
    country = units.columns["country"]
    of = units.columns.get("source") or [units.sources[0]] * len(country)
    others = {s for layer in layers if layer is not units for s in layer.sources}
    out = []
    for item in inputs:
        if pack.pack.name not in item["packs"]:
            continue
        record = {k: item[k] for k in ("source", "file", "sha256")}
        found = _FILE_COUNTRY.match(item["file"])
        one = found[1].upper() if found else None
        if one in gone and only in (None, item["source"]):
            continue
        if one in BY_ALPHA3:
            record["parts"] = [one]
        elif item["source"] in units.sources and item["source"] not in others:
            record["parts"] = sorted(
                {ALPHA3[c] for c, s in zip(country, of, strict=True) if s == item["source"]}
            )
        elif item["source"] in pack.pack[LAYER].sources and item["source"] not in others:
            continue  # nothing left from it
        out.append(record)
    if not out:
        raise ValueError(f"{pack.pack.name}: the build manifest names no input of it")
    return out


def without(path, countries, out, inputs, version=None, source=None):
    """The pack at `path` without the admin 2 units of `countries` (alpha-3), under `out`; `inputs` is a
    build manifest's list, `source` the only source whose units leave (None: any). Returns
    (.pw path, units removed, [layer still holding one])."""
    if unknown := sorted(set(countries) - set(BY_ALPHA3)):
        raise ValueError(f"no such country: {', '.join(unknown)}")
    drop = {BY_ALPHA3[c].alpha2 for c in countries}
    pack = Pack(path)
    name = pack.pack.name
    if LAYER not in pack.pack:
        raise NothingLeftError(f"{name} has no {LAYER} layer")
    leaving = _leaving(pack.pack[LAYER], drop, source)
    drop = set(pack.pack[LAYER].column("country")[leaving].tolist())
    if not drop:
        raise NothingLeftError(f"{name} holds no admin 2 unit of these countries")
    rows = {layer.name: _kept(layer, drop, source) for layer in pack.pack}
    if not len(rows[LAYER]):
        raise NothingLeftError(f"{name} would be empty: leave the pack out of the release")
    layers = [_layer_data(layer, rows[layer.name]) for layer in pack.pack]
    still = [x.name for x in layers if x.name != LAYER and drop & set(x.columns.get("country", ()))]
    version = version or pack.manifest["version"]
    record = _inputs(inputs, pack, layers, drop, source)
    folder = write_pack(
        out, name, version, layers, created=pack.manifest["created"], names=_index(pack, rows),
        about=_about(pack, layers, drop),
    )  # fmt: skip
    record = lockfile.write_inputs(folder, record)
    doc = json.loads(record.read_text(encoding="utf-8"))
    sha256, size = digest(path)
    removed = sorted(ALPHA3[c] for c in drop)
    doc["rebuilt_from"] = {"file": Path(path).name, "sha256": sha256, "size": size, "without": removed}
    record.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    target = Path(out) / "pw" / f"{name}-{version}.pw"
    target.parent.mkdir(parents=True, exist_ok=True)
    convert(folder, target, names=_names(pack, layers))
    return target, len(pack.pack[LAYER]) - len(rows[LAYER]), still


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.admin2.without", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("packs", type=Path, nargs="+", help="published packs, .pw files")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--countries", nargs="+", type=str.upper, help="ISO 3166-1 alpha-3")
    which.add_argument("--held", action="store_true", help="COD-AB's units the licence gate doesn't pass")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True, help="the release's build-manifest.json")
    parser.add_argument("--version", help="the packs' new version (default: the one they have)")
    args = parser.parse_args(argv)
    inputs = json.loads(args.inputs.read_text(encoding="utf-8"))["inputs"]
    countries, source = (sorted(HELD), COD_AB) if args.held else (args.countries, None)
    for path in args.packs:
        try:
            target, removed, still = without(path, countries, args.out, inputs, args.version, source)
        except NothingLeftError as e:
            print(f"{path}: not written, {e}")
            continue
        print(f"{target}: {removed:,} units removed, {target.stat().st_size:,} bytes")
        for layer in still:
            print(f"  its layer {layer} still holds one of these countries: decide on it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
