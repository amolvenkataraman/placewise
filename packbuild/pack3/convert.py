"""Schema 2 to schema 3: a pack directory in, one `.pw` file out (docs/pack-format.md, "Schema 3").

What changes on the way, so that every answer stays the same (the golden diff across the two is
the check):

- rows are sorted along a Hilbert curve (order 16) of each feature's point or bbox centre, ties
  in their old order; `<layer>/priority` keeps each row's old position, which is what readers
  break ties by (first match, equal distances, the order of every-match answers), and the
  polygon grid lists its candidates in that order, as before;
- every reference to a row follows it: the polygon grid, the search index's entries, ids and
  per-row tables;
- a layer's strings are NUL-terminated, in order of first use, and its str columns hold byte
  offsets into them;
- ids from a template keep the template, but its `repeat` numbering (which counts rows in row
  order) is dropped: the rows it numbered are stored as exceptions, so a range reader derives any
  id from its own row;
- new sections: `<layer>/fid` (stable 64-bit ids), `<layer>/fid.order`, and `<layer>/pcell/start`
  for point layers;
- the manifest merges pack.json, every layer.json and grid meta.json and names.json, and adds
  `requires`, `fallback`, `kind`, `covers`;
- with a names table file (packbuild.localnames.ship.tables), each named layer's location entries as
  `<layer>/names/*` in the new row order, the manifest's `names` and `languages`, and the names'
  sources in `sources` (packbuild.pack3.names).

The bytes are laid out by placewise._core.write_pw (crates/placewise-packwrite), which owns frame
sizes, codecs and order.
"""

import hashlib
import json
from pathlib import Path

import numpy as np

from placewise.constants import packs as consts
from placewise.packs._ids import IdTemplate, encode
from placewise.store.coverage import derive

HILBERT_ORDER = 16
POINT_LEVEL_MIN, POINT_LEVEL_MAX, POINT_PER_CELL = 4, 10, 64
ROWS_PER_FRAME = 1024
DTYPE_CODES = {"u1": 0, "i1": 1, "u2": 2, "i2": 3, "u4": 4, "i4": 5, "u8": 6, "i8": 7, "f4": 8, "f8": 9}
BOOL, UTF8, JSON, BYTES = 10, 11, 12, 13
SEARCH = "names"  # schema 2's directory of the search index; `search/` in schema 3


def hilbert(order, x, y):
    """Distance along the Hilbert curve of `order` of integer cells (x, y) (vectorised; the Rust
    reader's placewise_pack::pw::lookup::hilbert)."""
    x = np.asarray(x, dtype=np.int64).copy()
    y = np.asarray(y, dtype=np.int64).copy()
    n = 1 << order
    d = np.zeros_like(x)
    s = n >> 1
    while s > 0:
        rx = ((x & s) > 0).astype(np.int64)
        ry = ((y & s) > 0).astype(np.int64)
        d += s * s * ((3 * rx) ^ ry)
        flip = (ry == 0) & (rx == 1)
        x = np.where(flip, n - 1 - x, x)
        y = np.where(flip, n - 1 - y, y)
        swap = ry == 0
        x, y = np.where(swap, y, x), np.where(swap, x, y)
        s >>= 1
    return d


def cell16(lat, lon):
    """Order-16 cells of points in degrees (placewise_pack::pw::lookup::cell16)."""
    n = 65536.0
    x = np.clip(np.floor((np.asarray(lon, dtype=np.float64) + 180.0) / 360.0 * n), 0, n - 1)
    y = np.clip(np.floor((np.asarray(lat, dtype=np.float64) + 90.0) / 180.0 * n), 0, n - 1)
    return x.astype(np.int64), y.astype(np.int64)


def fids(ids):
    """Each id's fid: the first 8 bytes, big-endian, of SHA-256 of its UTF-8."""
    return np.array(
        [int.from_bytes(hashlib.sha256(i.encode()).digest()[:8], "big") for i in ids], dtype=np.uint64
    )


def _gather(starts, ends):
    """Concatenated aranges [starts[i], ends[i]) (int64)."""
    starts = np.asarray(starts, dtype=np.int64)
    lens = np.asarray(ends, dtype=np.int64) - starts
    total = int(lens.sum())
    if total == 0:
        return np.zeros(0, dtype=np.int64)
    first = np.repeat(starts - np.concatenate([[0], np.cumsum(lens)[:-1]]), lens)
    return first + np.arange(total, dtype=np.int64)


def _offsets(lens):
    return np.concatenate([[0], np.cumsum(np.asarray(lens, dtype=np.int64))]).astype(np.int64)


class Source:
    """A schema-2 pack directory, every listed file loaded."""

    def __init__(self, root):
        self.root = Path(root)
        self.pack = json.loads((self.root / consts.PACK_JSON).read_text(encoding="utf-8"))
        if self.pack.get("schema") not in (1, 2):
            raise ValueError(f"{root}: schema {self.pack.get('schema')} is not a directory pack")
        self.files = {}
        for rel in self.pack["files"]:
            path = self.root / rel
            if rel.endswith(".npy"):
                self.files[rel[: -len(".npy")]] = np.load(path, allow_pickle=False)
            elif rel.endswith(".json"):
                self.files[rel] = json.loads(path.read_text(encoding="utf-8"))
            else:
                self.files[rel[: -len(".bin")] if rel.endswith(".bin") else rel] = path.read_bytes()
        self.layers = {name: self.files[f"{name}/{consts.LAYER_JSON}"] for name in self.pack["layers"]}

    def ids(self, layer):
        from placewise import _core

        return _core.Pack(str(self.root)).ids(layer)


def _strings(blob, idx):
    return [blob[int(idx[k]) : int(idx[k + 1])] for k in range(len(idx) - 1)]


class Converter:
    def __init__(self, src, worldviews=None, names=None):
        """`worldviews`: packbuild.worldviews.tables.Tables, or None. `names`: (this pack's location
        entries {layer: {id: (region, entries)}}, the language policy, {decision: status}), or None
        for no names tables."""
        self.src = src
        self.worldviews = worldviews
        self.names = names
        self.ids = {}  # layer -> its ids, in the new row order
        self.f = dict(src.files)
        self.perm = {}
        self.manifest_layers = {}
        self.sections = {}

    def convert(self):
        for name, meta in self.src.layers.items():
            self._layer(name, dict(meta))
        if f"{SEARCH}/names.json" in self.f:
            self._search()
        manifest = self._manifest()
        if self.worldviews is not None:
            from packbuild.worldviews.tables import LAYERS

            ids = [i for layer in LAYERS for i in self.ids.get(layer, ())]
            keys, sections = self.worldviews.sections(ids)
            if keys:
                from placewise.constants.worldviews import SOURCE

                manifest.update(keys)
                manifest["sources"] = [
                    *manifest.get("sources", []),
                    *([] if SOURCE in manifest.get("sources", []) else [SOURCE]),
                ]
                self.sections.update(sections)
        if self.names is not None:
            from .names import add_location

            add_location(manifest, self.sections, self.manifest_layers, self.ids, self.names)
        return manifest, self.sections

    # --- one layer ---------------------------------------------------------------------------

    def _layer(self, name, meta):
        f, kind, n = self.f, meta["kind"], int(meta["count"])
        g = f"{name}/geom/"
        if kind == "point":
            lat, lon = f[g + "lat"] / 1e7, f[g + "lon"] / 1e7
        else:
            bb = f[g + "bbox"].astype(np.int64).reshape(-1, 4)
            s, w, nn, e = bb.T
            e = np.where(w > e, e + 3_600_000_000, e)
            lat = (s + nn) / 2 / 1e7
            lon = (w + e) / 2 / 1e7
            lon = np.where(lon > 180, lon - 360, lon)
        key = hilbert(HILBERT_ORDER, *cell16(lat, lon)) if n else np.zeros(0, np.int64)
        perm = np.lexsort((np.arange(n), key)).astype(np.int64)
        inv = np.empty(n, dtype=np.int64)
        inv[perm] = np.arange(n)
        self.perm[name] = (perm, inv)
        ids = list(np.asarray(self.src.ids(name), dtype=object)[perm]) if n else []
        self.ids[name] = ids
        out = {}
        # geometry
        if kind == "point":
            out["geom/lat"] = f[g + "lat"][perm].astype("<i4")
            out["geom/lon"] = f[g + "lon"][perm].astype("<i4")
        else:
            feat, part, ring = f[g + "feature"], f[g + "part"], f[g + "ring"]
            parts = _gather(feat[:-1][perm], feat[1:][perm])
            rings = _gather(part[:-1][parts], part[1:][parts])
            verts = _gather(ring[:-1][rings], ring[1:][rings])
            out["geom/feature"] = _offsets((feat[1:] - feat[:-1])[perm])
            out["geom/part"] = _offsets((part[1:] - part[:-1])[parts])
            out["geom/ring"] = _offsets((ring[1:] - ring[:-1])[rings])
            out["geom/lat"] = f[g + "lat"][verts].astype("<i4")
            out["geom/lon"] = f[g + "lon"][verts].astype("<i4")
            out["geom/bbox"] = f[g + "bbox"].reshape(-1, 4)[perm].astype("<i4")
            items = f[f"{name}/grid/items"].astype(np.int64)
            out["grid/cell"] = f[f"{name}/grid/cell"].astype("<i8")
            out["grid/items"] = inv[items].astype("<i4")  # same order: priority order
            inside = f[f"{name}/grid/inside"].astype(np.int64)
            out["grid/inside"] = np.where(inside >= 0, inv[np.maximum(inside, 0)], -1).astype("<i4")
            meta["grid"] = f[f"{name}/grid/{consts.GRID_META}"]
        if not np.array_equal(perm, np.arange(n)):
            out["priority"] = perm.astype("<u4")
        # ids: a template without its repeat; the rows it numbered become exceptions
        str_fields = [k for k, spec in meta["fields"].items() if spec["type"] == "str"]
        id_spec = meta["fields"].get("id", {})
        exception_rows, exception_ids = None, None
        if "template" in id_spec:
            columns = {
                k: [self._string(name, c) for c in f[f"{name}/col/{k}"][perm]]
                for k in str_fields
                if k != "id"
            }
            fitted = encode(f"layer {name}", IdTemplate(id_spec["template"]), ids, columns)
            if fitted is None:
                meta["fields"]["id"] = {"type": "str"}  # stored below
            else:
                spec, rows = fitted
                meta["fields"]["id"] = spec
                if len(rows):
                    exception_rows = rows.astype("<i4")
                    exception_ids = [ids[r] for r in rows.tolist()]
        # strings: NUL-terminated, in order of first use
        texts = {}  # string -> offset
        blob = bytearray(b"\0")
        texts[""] = 0

        def offset(s):
            at = texts.get(s)
            if at is None:
                b = s.encode("utf-8")
                if b"\0" in b:
                    raise ValueError(f"layer {name}: a string holds NUL: {s!r}")
                at = texts[s] = len(blob)
                blob.extend(b)
                blob.append(0)
            return at

        stored_str = [k for k in str_fields if not (k == "id" and "template" in meta["fields"]["id"])]
        decoded = {}
        for k in stored_str:
            if k == "id":
                decoded[k] = ids
            else:
                table = self._table(name)
                decoded[k] = [table[c] for c in f[f"{name}/col/{k}"][perm].tolist()]
        offs = {k: np.zeros(n, dtype="<u4") for k in stored_str}
        for r in range(n):
            for k in stored_str:
                offs[k][r] = offset(decoded[k][r])
        if exception_ids is not None:
            out["col/id.except_rows"] = exception_rows
            out["col/id.except_ids"] = np.array([offset(s) for s in exception_ids], dtype="<u4")
        if len(blob) >= 2**32:
            raise ValueError(f"layer {name}: strings past 4 GiB")
        for k in stored_str:
            out[f"col/{k}"] = offs[k]
        out["strings"] = bytes(blob)
        # other columns
        for k, spec in meta["fields"].items():
            if spec["type"] == "str":
                continue
            a = f[f"{name}/col/{k}"][perm]
            out[f"col/{k}"] = a
        # stable ids
        if n:
            fid = fids(ids)
            if len(np.unique(fid)) != n:
                raise ValueError(f"layer {name}: two features' fids collide")
            out["fid"] = fid.astype("<u8")
            out["fid.order"] = np.argsort(fid, kind="stable").astype("<u4")
        # point cells
        if kind == "point" and n:
            level = POINT_LEVEL_MIN
            while level < POINT_LEVEL_MAX:
                occupied = len(np.unique(key >> (2 * (HILBERT_ORDER - level))))
                if n / max(1, occupied) <= POINT_PER_CELL:
                    break
                level += 1
            cells = key[perm] >> (2 * (HILBERT_ORDER - level))
            start = np.zeros(4**level + 1, dtype=np.int64)
            start[1:] = np.cumsum(np.bincount(cells, minlength=4**level))
            out["pcell/start"] = start.astype("<u4")
            meta["pcell_level"] = level
        meta["order"] = "hilbert16"
        meta["rows_per_frame"] = ROWS_PER_FRAME
        meta["priority"] = "priority" in out
        meta.pop("name", None)
        self.manifest_layers[name] = meta
        for rel, data in out.items():
            self.sections[f"{name}/{rel}"] = data

    def _table(self, name):
        cache = self.__dict__.setdefault("_tables", {})
        if name not in cache:
            blob, idx = self.f[f"{name}/strings"], self.f[f"{name}/strings.idx"]
            cache[name] = [b.decode("utf-8") for b in _strings(blob, idx)]
        return cache[name]

    def _string(self, name, code):
        return self._table(name)[int(code)]

    # --- the search index ------------------------------------------------------------------------

    def _search(self):
        f, meta = self.f, self.f[f"{SEARCH}/names.json"]
        layers = meta["layers"]
        out = {}
        for rel, data in f.items():
            if rel.startswith(f"{SEARCH}/") and not rel.endswith(".json"):
                out[rel[len(SEARCH) + 1 :]] = data
        row = f[f"{SEARCH}/row"].astype(np.int64)
        lay = f[f"{SEARCH}/layer"]
        new = row.copy()
        for i, layer in enumerate(layers):
            hit = lay == i
            new[hit] = self.perm[layer][1][row[hit]]
        out["row"] = new.astype(f[f"{SEARCH}/row"].dtype)
        for layer in layers:
            perm, inv = self.perm[layer]
            out[f"ids/{layer}"] = inv[f[f"{SEARCH}/ids/{layer}"].astype(np.int64)].astype(
                f[f"{SEARCH}/ids/{layer}"].dtype
            )
            for per_row in ("entry", "inside", "radius"):
                key = f"{SEARCH}/{per_row}/{layer}"
                if key in f:
                    out[f"{per_row}/{layer}"] = f[key][perm]
        for rel, data in out.items():
            self.sections[f"search/{rel}"] = data
        self.search_meta = meta

    # --- the manifest ------------------------------------------------------------------------------

    def _manifest(self):
        pack = {k: v for k, v in self.src.pack.items() if k not in ("files", "layers", "schema")}
        name = pack["name"]
        coverage = derive(name, self.src.pack)
        manifest = {"schema": 3, **pack}
        manifest.setdefault("kind", coverage.kind)
        manifest.setdefault("covers", list(coverage.covers))
        manifest["requires"] = list(self.src.pack.get("requires", coverage.requires))
        manifest["fallback"] = self.src.pack.get("fallback", [] if coverage.kind == "base" else ["world"])
        manifest["converted_from"] = {"schema": self.src.pack["schema"]}
        manifest["layers"] = self.manifest_layers
        if hasattr(self, "search_meta"):
            manifest["search"] = self.search_meta
        return manifest


def section_list(sections):
    """(name, dtype code, shape, bytes) for write_pw."""
    out = []
    for name, data in sections.items():
        if isinstance(data, bytes | bytearray):
            code = UTF8 if name.endswith(("strings", "_keys")) else BYTES
            out.append((name, code, [len(data)], bytes(data)))
            continue
        a = np.ascontiguousarray(data)
        if a.dtype == np.bool_:
            code = BOOL
        else:
            a = a.astype(a.dtype.newbyteorder("<"), copy=False)
            code = DTYPE_CODES[a.dtype.str[1:]]
        out.append((name, code, list(a.shape), a.tobytes()))
    return out


def convert(
    src_dir,
    out_path,
    *,
    level=19,
    threads=1,
    compress=True,
    dictionaries=True,
    worldviews=None,
    names=None,
    prebuilt=False,
):
    """Convert the schema-2 pack at `src_dir` into `out_path` (a new file); returns the writer's
    report (a dict). `worldviews`: the worldview tables (packbuild.worldviews.tables.Tables) whose
    entries about the pack's features it carries, or None for none. `names`: as Converter's.
    `prebuilt`: with the prebuilt indexes (with_prebuilt), computed from an inflated first copy."""
    from placewise import _core

    manifest, sections = Converter(Source(src_dir), worldviews, names).convert()
    first = Path(out_path).with_name(Path(out_path).name + ".noindex") if prebuilt else Path(out_path)
    report = _core.write_pw(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        section_list(sections),
        str(first),
        level=level,
        threads=threads,
        compress=compress and not prebuilt,
        dictionaries=dictionaries,
    )
    if not prebuilt:
        return json.loads(report)
    try:
        return with_prebuilt(
            first, out_path, level=level, threads=threads, compress=compress, dictionaries=dictionaries
        )
    finally:
        first.unlink()


def with_prebuilt(src, out_path, *, level=19, threads=1, compress=True, dictionaries=True):
    """Write the schema-3 pack `src` again into `out_path` (a new file) with its prebuilt indexes
    (docs/pack-format.md, "Prebuilt indexes"), computed from the pack's own points and vertices by
    the reader's code (placewise._core.add_prebuilt); every other section keeps its bytes. Returns
    the writer's report (a dict)."""
    from placewise import _core

    report = _core.add_prebuilt(
        str(src), str(out_path), level=level, compress=compress, dictionaries=dictionaries, threads=threads
    )
    return json.loads(report)
