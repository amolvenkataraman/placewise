# ruff: noqa: E741, B007, F841, RUF005, RUF059  (throwaway spike code)
"""Throwaway prototype of the draft pack schema 3 layout (docs/pack-format-v3.md).

Not library code: nothing imports it, and it will be replaced by the Rust writer and reader. It
converts a schema-2 pack directory into a draft schema-3 file and reads one back the way a
range-reading client would, counting requests and bytes.

    uv run --with zstandard python -I spikes/schema3/s3.py convert <pack-dir> <out.pw> \
        --frame 65536 --order hilbert
"""

import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np
import zstandard

MAGIC = b"\x89PWP\r\n\x1a\n"
VERSION = 3
HEADER = struct.Struct(
    "<8sHHIQQ32s"
)  # magic, version, flags, header bytes, dir offset, dir length, dir sha256
HEADER_BYTES = 64
ENTRY = struct.Struct("<IHBBB3xQQQQQII32s")  # see pack-format-v3.md "Directory"
ALIGN = 64
DTYPES = ["u1", "i1", "u2", "i2", "u4", "i4", "u8", "i8", "f4", "f8", "json", "utf8", "b1"]
CODEC_RAW, CODEC_ZSTD, CODEC_DELTA = 0, 1, 2
HILBERT_BITS = 16
POINT_LEVEL_MAX = 10
POINT_PER_CELL = 64


# -- Hilbert ------------------------------------------------------------------------------------


def hilbert(bits, x, y):
    """Distance along the Hilbert curve of order `bits` for integer cells (x, y) (vectorised)."""
    x = np.asarray(x, dtype=np.int64).copy()
    y = np.asarray(y, dtype=np.int64).copy()
    n = 1 << bits
    d = np.zeros_like(x)
    s = n >> 1
    while s > 0:
        rx = (x & s) > 0
        ry = (y & s) > 0
        d += s * s * ((3 * rx.astype(np.int64)) ^ ry.astype(np.int64))
        flip = ~ry & rx
        x = np.where(flip, n - 1 - x, x)
        y = np.where(flip, n - 1 - y, y)
        swap = ~ry
        x, y = np.where(swap, y, x), np.where(swap, x, y)
        s >>= 1
    return d


def cell_xy(lat, lon, bits):
    n = 1 << bits
    x = np.clip(np.floor((np.asarray(lon) + 180.0) / 360.0 * n), 0, n - 1).astype(np.int64)
    y = np.clip(np.floor((np.asarray(lat) + 90.0) / 180.0 * n), 0, n - 1).astype(np.int64)
    return x, y


def hkey(lat, lon, bits=HILBERT_BITS):
    return hilbert(bits, *cell_xy(lat, lon, bits))


# -- reading schema 2 -----------------------------------------------------------------------------


def load_schema2(root):
    root = Path(root)
    manifest = json.loads((root / "pack.json").read_text())
    files = {}
    for rel in manifest["files"]:
        p = root / rel
        if rel.endswith(".npy"):
            files[rel] = np.load(p, allow_pickle=False)
        elif rel.endswith(".json"):
            files[rel] = json.loads(p.read_text())
        else:
            files[rel] = np.frombuffer(p.read_bytes(), dtype=np.uint8)
    return manifest, files


def e7(a):
    return np.asarray(a, dtype=np.float64) / 1e7


# -- spatial reordering ---------------------------------------------------------------------------


def _strings_renumber(files, layer, perm):
    """Renumber a layer's string table in order of first use, scanning rows in their new order."""
    meta = files[f"{layer}/layer.json"]
    str_cols = [
        f for f, s in meta["fields"].items() if s["type"] == "str" and f"{layer}/col/{f}.npy" in files
    ]
    idx = files[f"{layer}/strings.idx.npy"]
    blob = files[f"{layer}/strings.bin"]
    m = len(idx) - 1
    seen = np.full(m, -1, dtype=np.int64)
    order = [0]
    seen[0] = 0
    stacked = np.stack([files[f"{layer}/col/{f}.npy"][perm] for f in str_cols], axis=1) if str_cols else None
    extra = [files[k] for k in (f"{layer}/col/id.except_ids.npy",) if k in files]
    flat = (
        np.concatenate([stacked.ravel()] + [e.ravel() for e in extra])
        if stacked is not None
        else np.zeros(0, np.int64)
    )
    _, first = np.unique(flat, return_index=True)
    uniq = flat[np.sort(first)]
    for k in uniq:
        if seen[k] < 0:
            seen[k] = len(order)
            order.append(int(k))
    for k in range(m):  # strings no column uses (should be none) keep a place at the end
        if seen[k] < 0:
            seen[k] = len(order)
            order.append(k)
    order = np.array(order, dtype=np.int64)
    lens = idx[order + 1] - idx[order]
    new_idx = np.zeros(m + 1, dtype=idx.dtype)
    new_idx[1:] = np.cumsum(lens)
    new_blob = np.concatenate([blob[idx[k] : idx[k + 1]] for k in order]) if m else blob
    files[f"{layer}/strings.idx.npy"] = new_idx
    files[f"{layer}/strings.bin"] = new_blob
    for f in str_cols:
        files[f"{layer}/col/{f}.npy"] = seen[files[f"{layer}/col/{f}.npy"]].astype(np.int32)
    if extra:
        k = f"{layer}/col/id.except_ids.npy"
        files[k] = seen[files[k]].astype(np.int32)


def reorder_hilbert(manifest, files):
    """Put every layer's features in Hilbert order of their point or bbox centre. Polygon layers
    keep their first-match order as a `priority` section; grid items stay in priority order."""
    perms = {}
    for layer in manifest["layers"]:
        meta = files[f"{layer}/layer.json"]
        n = meta["count"]
        if meta["kind"] == "point":
            lat, lon = e7(files[f"{layer}/geom/lat.npy"]), e7(files[f"{layer}/geom/lon.npy"])
        else:
            bb = files[f"{layer}/geom/bbox.npy"].astype(np.int64)
            s, w, nn, e = bb.T
            e = np.where(w > e, e + 3_600_000_000, e)
            lat, lon = e7((s + nn) / 2), e7((w + e) / 2)
            lon = np.where(lon > 180, lon - 360, lon)
        perm = np.argsort(hkey(lat, lon), kind="stable")
        inv = np.empty(n, dtype=np.int64)
        inv[perm] = np.arange(n)
        perms[layer] = (perm, inv)
        for rel in list(files):
            if rel.startswith(f"{layer}/col/") and not rel.endswith((".except_rows.npy", ".except_ids.npy")):
                files[rel] = files[rel][perm]
        if f"{layer}/col/id.except_rows.npy" in files:
            rows = inv[files[f"{layer}/col/id.except_rows.npy"]]
            o = np.argsort(rows)
            files[f"{layer}/col/id.except_rows.npy"] = rows[o].astype(np.int32)
            files[f"{layer}/col/id.except_ids.npy"] = files[f"{layer}/col/id.except_ids.npy"][o]
        if meta["kind"] == "point":
            for c in ("lat", "lon"):
                files[f"{layer}/geom/{c}.npy"] = files[f"{layer}/geom/{c}.npy"][perm]
        else:
            g = f"{layer}/geom/"
            feat, part, ring = files[g + "feature.npy"], files[g + "part.npy"], files[g + "ring.npy"]
            new_feat, new_part, new_ring, vidx = [0], [0], [0], []
            for f in perm:
                for p in range(feat[f], feat[f + 1]):
                    for r in range(part[p], part[p + 1]):
                        vidx.append(np.arange(ring[r], ring[r + 1]))
                        new_ring.append(new_ring[-1] + ring[r + 1] - ring[r])
                    new_part.append(new_part[-1] + part[p + 1] - part[p])
                new_feat.append(new_feat[-1] + feat[f + 1] - feat[f])
            vidx = np.concatenate(vidx) if vidx else np.zeros(0, np.int64)
            files[g + "lat.npy"] = files[g + "lat.npy"][vidx]
            files[g + "lon.npy"] = files[g + "lon.npy"][vidx]
            files[g + "feature.npy"] = np.array(new_feat, dtype=np.int64)
            files[g + "part.npy"] = np.array(new_part, dtype=np.int64)
            files[g + "ring.npy"] = np.array(new_ring, dtype=np.int64)
            files[g + "bbox.npy"] = files[g + "bbox.npy"][perm]
            items = files[f"{layer}/grid/items.npy"]
            files[f"{layer}/grid/items.npy"] = inv[items].astype(np.int32)  # order kept: priority
            inside = files[f"{layer}/grid/inside.npy"]
            files[f"{layer}/grid/inside.npy"] = np.where(inside >= 0, inv[np.maximum(inside, 0)], -1).astype(
                np.int32
            )
            files[f"{layer}/priority.npy"] = perm.astype(np.uint32)  # first-match rank of each row
        _strings_renumber(files, layer, perm)
    if "names/names.json" in files:
        nl = files["names/names.json"]["layers"]
        lay, row = files["names/layer.npy"], files["names/row.npy"].astype(np.int64)
        new_row = row.copy()
        for i, layer in enumerate(nl):
            m = lay == i
            new_row[m] = perms[layer][1][row[m]]
        files["names/row.npy"] = new_row.astype(np.int32)
        for layer in nl:
            perm, inv = perms[layer]
            files[f"names/ids/{layer}.npy"] = inv[files[f"names/ids/{layer}.npy"]].astype(np.int32)
            for d in ("entry", "inside", "radius"):
                k = f"names/{d}/{layer}.npy"
                if k in files:
                    files[k] = files[k][perm]
    return perms


def point_index(manifest, files, hilbert_order):
    """A prebuilt point-cell index per point layer (schema 2 builds one at run time).
    Hilbert order: dense offsets per level-L Hilbert cell (points of a cell are contiguous).
    Original order: offsets plus an item list of rows, as the polygon grid."""
    out = {}
    for layer in manifest["layers"]:
        meta = files[f"{layer}/layer.json"]
        if meta["kind"] != "point":
            continue
        lat, lon = e7(files[f"{layer}/geom/lat.npy"]), e7(files[f"{layer}/geom/lon.npy"])
        level = 4
        while level < POINT_LEVEL_MAX:
            keys = hkey(lat, lon, level)
            if len(lat) / max(1, len(np.unique(keys))) <= POINT_PER_CELL:
                break
            level += 1
        keys = hkey(lat, lon, level)
        counts = np.bincount(keys, minlength=4**level)
        start = np.zeros(4**level + 1, dtype=np.uint32)
        start[1:] = np.cumsum(counts)
        files[f"{layer}/pcell/start.npy"] = start
        if not hilbert_order:
            files[f"{layer}/pcell/items.npy"] = np.argsort(keys, kind="stable").astype(np.int32)
        meta["pcell_level"] = level
        out[layer] = level
    return out


# -- writing --------------------------------------------------------------------------------------


def is_index(name):
    """Sections a lookup reads before it knows which features it needs: small, read first."""
    return (
        "/grid/" in name
        or "/pcell/" in name
        or any(
            name.split(".npy")[0].endswith(x)
            for x in ("/geom/bbox", "/geom/feature", "/geom/part", "/geom/ring", "/priority")
        )
    )


def nul_strings(manifest, files):
    """String columns hold byte offsets (u4) into a blob of NUL-terminated strings, offset 0 the
    empty string, instead of indexes into an offsets table (saves the table and a read)."""
    for layer in manifest["layers"]:
        idx = files.pop(f"{layer}/strings.idx.npy")
        blob = files[f"{layer}/strings.bin"].tobytes()
        parts, offs, pos = [b"\0"], np.zeros(len(idx) - 1, dtype=np.int64), 1
        for k in range(1, len(idx) - 1):
            sbytes = blob[idx[k] : idx[k + 1]]
            assert b"\0" not in sbytes
            offs[k] = pos
            parts.append(sbytes + b"\0")
            pos += len(sbytes) + 1
        files[f"{layer}/strings.bin"] = np.frombuffer(b"".join(parts), dtype=np.uint8)
        meta = files[f"{layer}/layer.json"]
        for f, spec in meta["fields"].items():
            k = f"{layer}/col/{f}.npy"
            if spec["type"] == "str" and k in files:
                files[k] = offs[files[k]].astype(np.uint32)
        k = f"{layer}/col/id.except_ids.npy"
        if k in files:
            files[k] = offs[files[k]].astype(np.uint32)


def _priority(rel):
    """Section order in the file: small index sections first, then columns, geometry, strings,
    then the name index."""
    if rel.startswith("names/"):
        return 5
    if is_index(rel):
        return 1
    if "/col/" in rel:
        return 2
    if "/geom/" in rel:
        return 3
    return 4


def sections_of(manifest, files):
    """(name, dtype, shape, raw bytes) per section, manifest first."""
    man = {k: v for k, v in manifest.items() if k != "files"}
    man["schema"] = 3
    man["layers"] = {l: files[f"{l}/layer.json"] for l in manifest["layers"]}
    for l in manifest["layers"]:
        if f"{l}/grid/meta.json" in files:
            man["layers"][l]["grid"] = files[f"{l}/grid/meta.json"]
    if "names/names.json" in files:
        man["names"] = files["names/names.json"]
    out = [("manifest", "json", (0,), json.dumps(man, sort_keys=True, separators=(",", ":")).encode())]
    rels = sorted((r for r in files if not r.endswith(".json")), key=lambda r: (_priority(r), r))
    for rel in rels:
        a = files[rel]
        name = rel[: -len(".npy")] if rel.endswith(".npy") else rel
        if rel.endswith(".bin"):
            out.append((name, "utf8" if "strings" in rel or "keys" in rel else "u1", a.shape, a.tobytes()))
        else:
            a = np.ascontiguousarray(a)
            dt = a.dtype.newbyteorder("<").str[1:] if a.dtype.byteorder not in "|" else a.dtype.str[1:]
            out.append((name, dt, a.shape, a.astype(a.dtype.newbyteorder("<")).tobytes()))
    return out


def _delta_shuffle(raw, width):
    """Codec 2's transform of one frame: wrapping differences of consecutive integers (the first
    against 0), zigzagged, then byte planes (all first bytes, all second bytes ...)."""
    u = np.frombuffer(raw, dtype=f"<u{width}")
    d = np.diff(u, prepend=u.dtype.type(0))  # wraps
    sd = d.view(f"<i{width}")
    z = ((sd << 1) ^ (sd >> (8 * width - 1))).view(f"<u{width}")
    return z.view(np.uint8).reshape(-1, width).T.tobytes()


def _undelta_shuffle(buf, width):
    planes = np.frombuffer(buf, dtype=np.uint8).reshape(width, -1)
    z = planes.T.copy().view(f"<u{width}").ravel()
    sd = (z >> 1).view(f"<i{width}") ^ -(z & 1).view(f"<i{width}")
    return np.cumsum(sd.view(f"<u{width}"), dtype=f"<u{width}").tobytes()


def _frames(raw, frame, level, codec, width):
    c = zstandard.ZstdCompressor(level=level, write_checksum=False, write_content_size=True)
    if frame <= 0:
        frame = max(1, len(raw))
    out = []
    for i in range(0, len(raw), frame):
        piece = raw[i : i + frame]
        out.append(c.compress(_delta_shuffle(piece, width) if codec == CODEC_DELTA else piece))
    return out or [c.compress(b"")]


def mixed_frames(small=16384, large=65536):
    """Small frames for sections read an element at a time (indexes, columns), large ones for
    sections read in runs (coordinates, strings, the search index)."""

    def f(name):
        if name.startswith("names/") or "/geom/lat" in name or "/geom/lon" in name:
            return large
        return small

    return f


INT_WIDTH = {"u2": 2, "i2": 2, "u4": 4, "i4": 4, "u8": 8, "i8": 8}


def write_v3(path, sections, frame, level=19, compress=True, frame_hash=16, delta=False, rowgroups=None):
    """Write a draft schema-3 file. frame: raw bytes per frame (0: one frame per section), or a
    function of the section name. delta: try codec 2 (delta + shuffle + zstd) on integer
    sections. rowgroups: {layer: (rows, rows per frame)}: that layer's row-aligned sections
    (columns, bbox, point coordinates) are cut every `rows per frame` rows and their frames
    interleaved in the file, so one row's values in every column are one byte range."""
    frame_of = frame if callable(frame) else (lambda _name, _f=frame: _f)
    rowgroups = rowgroups or {}
    names = b""
    entries = []
    for name, dt, shape, raw in sections:
        layer = name.split("/")[0]
        grouped = (
            layer in rowgroups
            and len(shape) >= 1
            and shape[0] == rowgroups[layer][0]
            and (
                "/col/" in name
                or name.endswith(("/geom/bbox", "/priority", "/fid"))
                or (
                    name.endswith(("/geom/lat", "/geom/lon"))
                    and f"{layer}/geom/feature" not in [x[0] for x in sections]
                )
            )
            and not name.endswith((".except_rows", ".except_ids"))
        )
        if grouped:
            rowbytes = len(raw) // max(1, shape[0])
            fs = rowgroups[layer][1] * rowbytes
        else:
            fs = frame_of(name)
        codec, stored = CODEC_RAW, [raw]
        if compress and raw:
            frames = _frames(raw, fs, level, CODEC_ZSTD, 1)
            if sum(map(len, frames)) < 0.9 * len(raw):
                codec, stored = CODEC_ZSTD, frames
            if delta and dt in INT_WIDTH and "/col/" not in name:
                df = _frames(raw, fs, level, CODEC_DELTA, INT_WIDTH[dt])
                if sum(map(len, df)) < 0.95 * sum(map(len, stored)):
                    codec, stored = CODEC_DELTA, df
        if codec == CODEC_RAW:
            grouped = False
        entries.append(
            dict(
                name=name,
                name_off=len(names),
                name_len=len(name.encode()),
                dt=DTYPES.index(dt),
                codec=codec,
                shape=(list(shape) + [0, 0])[:2],
                ndim=len(shape),
                raw_len=len(raw),
                frame=(fs if fs > 0 else len(raw)) if codec else 0,
                stored=stored,
                group=layer if grouped else None,
                sha=hashlib.sha256(raw).digest(),
            )
        )
        names += name.encode()
    # physical layout: sections in order; a layer's grouped sections go out together, interleaved
    placed, done_groups, order = [], set(), []
    for e in entries:
        if e["group"] is None:
            order.append([e])
        elif e["group"] not in done_groups:
            done_groups.add(e["group"])
            order.append([x for x in entries if x["group"] == e["group"]])
    n_frames = sum(len(e["stored"]) for e in entries if e["codec"])
    fe = 12 + frame_hash
    dir_len = 16 + ENTRY.size * len(entries) + len(names) + fe * n_frames
    pos = -(-(HEADER_BYTES + dir_len) // ALIGN) * ALIGN
    chunks = []
    for grp in order:
        pad = -(-pos // ALIGN) * ALIGN - pos
        chunks.append(b"\0" * pad)
        pos += pad
        if len(grp) == 1:
            e = grp[0]
            e["off"], e["frame_offs"] = pos, []
            for f in e["stored"]:
                e["frame_offs"].append(pos)
                chunks.append(f)
                pos += len(f)
            e["len"] = pos - e["off"]
        else:
            for e in grp:
                e["frame_offs"] = []
            for k in range(max(len(e["stored"]) for e in grp)):
                for e in grp:
                    if k < len(e["stored"]):
                        if k == 0:
                            e["off"] = pos
                        e["frame_offs"].append(pos)
                        chunks.append(e["stored"][k])
                        pos += len(e["stored"][k])
            for e in grp:
                e["len"] = sum(map(len, e["stored"]))
    dir_bytes = struct.pack("<IIII", len(entries), len(names), fe * n_frames, frame_hash)
    ft = b""
    for e in entries:
        dir_bytes += ENTRY.pack(
            e["name_off"],
            e["name_len"],
            e["dt"],
            e["codec"],
            e["ndim"],
            e["shape"][0],
            e["shape"][1],
            e["off"],
            e["len"],
            e["raw_len"],
            e["frame"],
            len(e["stored"]) if e["codec"] else 0,
            e["sha"],
        )
        if e["codec"]:
            for off, f in zip(e["frame_offs"], e["stored"], strict=True):
                ft += struct.pack("<QI", off, len(f)) + hashlib.sha256(f).digest()[:frame_hash]
    dir_bytes += names + ft
    assert len(dir_bytes) == dir_len, (len(dir_bytes), dir_len)
    head = HEADER.pack(
        MAGIC, VERSION, 0, HEADER_BYTES, HEADER_BYTES, dir_len, hashlib.sha256(dir_bytes).digest()
    )
    head += b"\0" * (HEADER_BYTES - len(head))
    data = head + dir_bytes
    data += b"\0" * (-(-len(data) // ALIGN) * ALIGN - len(data))
    body = b"".join(chunks)
    Path(path).write_bytes(data + body)
    assert len(data) + len(body) == pos
    return len(data), pos


# -- reading --------------------------------------------------------------------------------------


class Source:
    """Byte source with request accounting: a local buffer, or HTTP Range against a URL."""

    def __init__(self, path=None, url=None):
        self.buf = Path(path).read_bytes() if path else None
        self.url = url
        self.requests = 0
        self.bytes = 0

    def get(self, start, stop):
        self.requests += 1
        self.bytes += stop - start
        if self.buf is not None:
            return self.buf[start:stop]
        import urllib.request

        req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{stop - 1}"})
        with urllib.request.urlopen(req) as r:
            assert r.status == 206, r.status
            return r.read()


class V3:
    def __init__(self, src, head_guess=65536):
        self.src = src
        first = src.get(0, head_guess)
        magic, ver, flags, hb, doff, dlen, dsha = HEADER.unpack_from(first)
        assert magic == MAGIC and ver == VERSION
        if doff + dlen > len(first):
            first += src.get(len(first), doff + dlen)
        d = first[doff : doff + dlen]
        assert hashlib.sha256(d).digest() == dsha
        self.head_bytes = doff + dlen
        n, names_len, ft_len, fh = struct.unpack_from("<IIII", d)
        p = 16
        raw_entries = [ENTRY.unpack_from(d, p + i * ENTRY.size) for i in range(n)]
        p += n * ENTRY.size
        names = d[p : p + names_len]
        p += names_len
        ft = d[p : p + ft_len]
        self.sections = {}
        fpos = 0
        fe = 12 + fh
        for no, nl, dt, codec, ndim, s0, s1, off, length, raw_len, frame, nfr, sha in raw_entries:
            name = names[no : no + nl].decode()
            frames = []
            if codec != CODEC_RAW:
                for i in range(nfr):
                    frames.append(struct.unpack_from("<QI", ft, fpos + i * fe))
                fpos += nfr * fe
            self.sections[name] = dict(
                dt=DTYPES[dt],
                codec=codec,
                shape=(s0, s1)[:ndim],
                off=off,
                length=length,
                raw_len=raw_len,
                frame=frame,
                frames=frames,
            )
        self.cache = {}  # (section, frame) -> bytes
        self.rounds = 0
        man = self.read_bytes_round([("manifest", 0, self.sections["manifest"]["raw_len"])])["manifest", 0]
        self.manifest = json.loads(man)

    def _spans(self, name, a, b):
        """File spans (frame keys) covering raw bytes [a, b) of a section."""
        s = self.sections[name]
        if s["codec"] == CODEC_RAW:
            return [((name, "raw", a, b), s["off"] + a, b - a)]
        f0, f1 = a // s["frame"], (max(b, a + 1) - 1) // s["frame"]
        return [((name, i), *s["frames"][i]) for i in range(f0, f1 + 1)]

    def read_bytes_round(self, wants, gap=0):
        """One round trip: fetch every uncached span `wants` (section, raw start, raw stop) need,
        coalescing adjacent ones into one request; return the raw bytes per want."""
        need = {}
        for name, a, b in wants:
            for key, off, ln in self._spans(name, a, b):
                if key not in self.cache:
                    need[key] = (off, ln)
        if need:
            self.rounds += 1
            items = sorted(need.items(), key=lambda kv: kv[1][0])
            groups, cur = [], [items[0]]
            for it in items[1:]:
                prev_end = cur[-1][1][0] + cur[-1][1][1]
                if it[1][0] - prev_end <= gap + ALIGN:
                    cur.append(it)
                else:
                    groups.append(cur)
                    cur = [it]
            groups.append(cur)
            d = zstandard.ZstdDecompressor()
            for g in groups:
                start, stop = g[0][1][0], g[-1][1][0] + g[-1][1][1]
                blob = self.src.get(start, stop)
                for key, (off, ln) in g:
                    piece = blob[off - start : off - start + ln]
                    if key[1] == "raw":
                        self.cache[key] = piece
                    else:
                        sec = self.sections[key[0]]
                        dec = d.decompress(piece)
                        if sec["codec"] == CODEC_DELTA:
                            dec = _undelta_shuffle(dec, INT_WIDTH[sec["dt"]])
                        self.cache[key] = dec
        out = {}
        for name, a, b in wants:
            s = self.sections[name]
            if s["codec"] == CODEC_RAW:
                out[name, a] = self.cache[name, "raw", a, b]
            else:
                fr = s["frame"]
                buf = b"".join(self.cache[name, i] for i in range(a // fr, (max(b, a + 1) - 1) // fr + 1))
                out[name, a] = buf[a - (a // fr) * fr : b - (a // fr) * fr]
        return out

    def elems(self, wants):
        """One round: wants = [(section, start elem, stop elem)] -> list of arrays."""
        bw = []
        for name, a, b in wants:
            s = self.sections[name]
            itemsize = np.dtype(s["dt"]).itemsize if s["dt"] not in ("json", "utf8") else 1
            per = itemsize * (int(np.prod(s["shape"][1:])) if len(s["shape"]) > 1 else 1)
            bw.append((name, a * per, b * per))
        raw = self.read_bytes_round(bw)
        out = []
        for (name, a, b), (_, ba, _bb) in zip(wants, bw, strict=True):
            s = self.sections[name]
            if s["dt"] in ("json", "utf8"):
                out.append(raw[name, ba])
            else:
                arr = np.frombuffer(raw[name, ba], dtype="<" + s["dt"])
                if len(s["shape"]) > 1:
                    arr = arr.reshape(-1, *s["shape"][1:])
                out.append(arr)
        return out


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "convert":
        src, out, frame, order = sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
        man, files = load_schema2(src)
        if order == "hilbert":
            reorder_hilbert(man, files)
        point_index(man, files, order == "hilbert")
        print(write_v3(out, sections_of(man, files), frame))
