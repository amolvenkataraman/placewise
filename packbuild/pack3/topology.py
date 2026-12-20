"""Simplify polygon layers together, keeping neighbours' shared borders shared
(docs/pack-format.md, "Overview geometry", "Keeping neighbours' topology").

1. Every ring of every layer given is cut into **arcs** at nodes: the vertices where the set of
   rings sharing an edge changes (a vertex with other than two distinct neighbours over all the
   rings that pass through it). Vertices match by exact equality of their e7 coordinates. A ring
   with no node is one closed arc, started at its lowest vertex.
2. Each distinct arc (the same vertices in either direction) is simplified once, with
   Douglas-Peucker and its end points fixed, in the plane the caller chooses (e7 degrees for
   lookup outlines, Web Mercator metres for drawing). Every ring that uses the arc gets the same
   vertices, so two neighbours stay neighbours: no gap or sliver opens between them.
3. The rings are rebuilt from their simplified arcs.

Douglas-Peucker keeps a subset of the original vertices, and every vertex it drops lies within the
tolerance of the segment that replaces it, so the simplified outline is within the tolerance of
the original everywhere (and the original of it): a point farther than the tolerance from every
simplified edge of a feature is inside the simplified feature exactly when it is inside the
original (`world_admin`, which states this per layer).
"""

import itertools

import numpy as np

from packbuild.polygons import _keep_many


class Rings:
    """One polygon layer's rings: e7 `lat`, `lon` (int32) and `ring` offsets (ring r is vertices
    ring[r]..ring[r + 1], closed implicitly)."""

    def __init__(self, lat, lon, ring):
        self.lat = np.asarray(lat, dtype=np.int64)
        self.lon = np.asarray(lon, dtype=np.int64)
        self.ring = np.asarray(ring, dtype=np.int64)

    def __len__(self):
        return len(self.ring) - 1


def _vertex_ids(layers):
    """A global id per distinct (lat, lon), for every vertex of every layer, concatenated."""
    if not layers:
        return np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros(0, np.int64)
    keys = np.concatenate([(r.lat << 32) | (r.lon & 0xFFFFFFFF) for r in layers])
    uniq, ids = np.unique(keys, return_inverse=True)
    lat = (uniq >> 32).astype(np.int64)
    lon = (uniq & 0xFFFFFFFF).astype(np.int64)
    lon = np.where(lon >= 1 << 31, lon - (1 << 32), lon)
    return ids.astype(np.int64), lat, lon


def _ring_sequences(layers, ids):
    """Per layer, per ring: its vertex ids without consecutive repeats (closing repeat included)."""
    out, base = [], 0
    for r in layers:
        rings = []
        for k in range(len(r)):
            seq = ids[base + r.ring[k] : base + r.ring[k + 1]]
            if len(seq):
                keep = np.ones(len(seq), dtype=bool)
                keep[1:] = seq[1:] != seq[:-1]
                seq = seq[keep]
                while len(seq) > 1 and seq[-1] == seq[0]:
                    seq = seq[:-1]
            rings.append(seq)
        out.append(rings)
        base += len(r.lat)
    return out


def _nodes(sequences, count):
    """Vertices with other than two distinct neighbours over every ring passing through them."""
    a, b = [], []
    for rings in sequences:
        for seq in rings:
            if len(seq) >= 2:
                a.append(seq)
                b.append(np.roll(seq, -1))
    if not a:
        return np.zeros(count, dtype=bool)
    a, b = np.concatenate(a), np.concatenate(b)
    pairs = np.unique(np.concatenate([np.stack([a, b], 1), np.stack([b, a], 1)]), axis=0)
    degree = np.bincount(pairs[:, 0], minlength=count)
    return degree != 2


def _arc_key(seq):
    """A distinct arc's key and whether `seq` runs against it: the lower of its two directions."""
    fwd, rev = tuple(seq.tolist()), tuple(seq[::-1].tolist())
    return (fwd, False) if fwd <= rev else (rev, True)


def _closed_key(seq):
    """A closed arc's key and whether `seq` runs against it: started at its lowest vertex, in the
    lower of its two directions."""
    k = int(np.argmin(seq))
    fwd = np.roll(seq, -k)
    rev = np.roll(fwd[::-1], 1)
    f, r = tuple(fwd.tolist()), tuple(rev.tolist())
    return (f, False) if f <= r else (r, True)


class Arcs:
    """The layers' rings cut into distinct arcs (built once; simplify as often as needed)."""

    def __init__(self, layers):
        ids, self.lat, self.lon = _vertex_ids(layers)
        sequences = _ring_sequences(layers, ids)
        node = _nodes(sequences, len(self.lat))
        index = {}  # key -> arc number
        self.keys, self.closed = [], []
        self.uses = []  # per layer, per ring: None, ("closed", arc, rev) or ("open", [(arc, rev)])

        def arc(key, closed):
            at = index.get(key)
            if at is None:
                at = index[key] = len(self.keys)
                self.keys.append(key)
                self.closed.append(closed)
            return at

        for rings in sequences:
            per = []
            for seq in rings:
                if len(seq) < 2:
                    per.append(None)
                    continue
                cut = np.flatnonzero(node[seq])
                if not len(cut):
                    key, rev = _closed_key(seq)
                    per.append(("closed", arc(key, True), rev))
                    continue
                rolled = np.roll(seq, -int(cut[0]))
                bounds = np.append(cut - cut[0], len(seq))
                pieces = []
                for i in range(len(bounds) - 1):
                    part = np.append(rolled[bounds[i] : bounds[i + 1]], rolled[bounds[i + 1] % len(seq)])
                    key, rev = _arc_key(part)
                    pieces.append((arc(key, False), rev))
                per.append(("open", pieces))
            self.uses.append(per)

    def simplify(self, tolerance, plane=None, tolerances=None, restore=None):
        """Each arc's kept vertex ids (a closed one closed again: first == last), Douglas-Peucker
        to `tolerance`, or to `tolerances[arc]` for the arcs that dict names (0: kept whole).
        `restore` ({arc: {(a, b)}}, a < b) puts back the original vertices between the ends of
        those simplified edges."""
        tolerances = tolerances or {}
        per = [tolerances.get(i, tolerance) for i in range(len(self.keys))]
        kept = _simplify_arcs(list(zip(self.keys, self.closed, strict=True)), self.lat, self.lon, per, plane)
        for idx, edges in (restore or {}).items():
            line = np.asarray(self.keys[idx] + ((self.keys[idx][0],) if self.closed[idx] else ()))
            v = kept[idx]
            pos = np.empty(len(v), dtype=np.int64)  # kept is a subsequence of the line
            at = 0
            for i, vid in enumerate(v.tolist()):
                while line[at] != vid:
                    at += 1
                pos[i] = at
                at += 1 if i < len(v) - 1 else 0
            keep = np.zeros(len(line), dtype=bool)
            keep[pos] = True
            for i in range(len(v) - 1):
                if (min(v[i], v[i + 1]), max(v[i], v[i + 1])) in edges:
                    keep[pos[i] : pos[i + 1] + 1] = True
            kept[idx] = line[keep]
        return kept

    def simplify_split(self, loose, tight, near, plane=None):
        """Each arc's kept vertex ids, as [simplify][Arcs.simplify] gives them, but to `tight`
        along the stretches of the arc near something (`near`, a bool per vertex id: the edges
        with an end near, or next to one that is) and to `loose` elsewhere. An arc is cut where
        the two meet; the cut vertex is kept, so neighbours sharing the arc still share it."""
        near = np.asarray(near, dtype=bool)
        lines, tols, owner = [], [], []
        for idx, (key, closed) in enumerate(zip(self.keys, self.closed, strict=True)):
            line = np.asarray((*key, key[0]) if closed else key, dtype=np.int64)
            f = near[line]
            if len(line) > 2:  # dilate by one vertex along the line
                f = f | np.r_[f[1:], False] | np.r_[False, f[:-1]]
            edge = f[:-1] | f[1:] if len(line) > 1 else np.zeros(0, dtype=bool)
            if not len(edge) or edge.all() == edge.any():  # one stretch: the arc as it is
                lines.append((key, closed))
                tols.append(tight if len(edge) and edge[0] else loose)
                owner.append(idx)
                continue
            cuts = np.flatnonzero(edge[1:] != edge[:-1]) + 1  # vertex positions where it changes
            bounds = [0, *cuts.tolist(), len(line) - 1]
            for a, b in itertools.pairwise(bounds):
                lines.append((tuple(line[a : b + 1].tolist()), False))
                tols.append(tight if edge[a] else loose)
                owner.append(idx)
        kept_parts = _simplify_arcs(lines, self.lat, self.lon, tols, plane)
        kept = [None] * len(self.keys)
        for idx, part in zip(owner, kept_parts, strict=True):
            kept[idx] = part if kept[idx] is None else np.concatenate([kept[idx], part[1:]])
        return kept

    def rings(self, kept):
        """Per layer, per ring: its vertex ids from the arcs' `kept` vertices, closed implicitly."""
        out = []
        for per in self.uses:
            rings = []
            for use in per:
                if use is None:
                    rings.append(np.zeros(0, dtype=np.int64))
                elif use[0] == "closed":
                    _, idx, rev = use
                    v = kept[idx][:-1]  # without the closing repeat
                    rings.append(np.roll(v[::-1], 1) if rev else v)
                else:
                    parts = [(kept[idx][::-1] if rev else kept[idx])[:-1] for idx, rev in use[1]]
                    rings.append(np.concatenate(parts))  # each arc's last vertex starts the next
            out.append(rings)
        return out

    def arcs_with_edges(self, kept, edges):
        """{arc: its edges among `edges`} ({(a, b)} vertex ids, a < b) in the arcs' `kept`
        vertices."""
        found = {}
        for idx, v in enumerate(kept):
            if len(v) >= 2:
                lo, hi = np.minimum(v[:-1], v[1:]), np.maximum(v[:-1], v[1:])
                hit = {(a, b) for a, b in zip(lo.tolist(), hi.tolist(), strict=True) if (a, b) in edges}
                if hit:
                    found[idx] = hit
        return found


def simplify(layers, tolerance, plane=None):
    """The layers' rings simplified together to `tolerance`: per layer, a list per ring of kept
    vertex ids, in the ring's order and closed implicitly; and the ids' lat, lon (e7, int64).
    `plane(lat_e7, lon_e7) -> (x, y)` is where distances are measured (default: e7 degrees as they
    are, x = lon). An arc that collapses keeps its two ends (a closed ring, its first vertex), so
    a ring smaller than the tolerance comes out with fewer than three corners: callers drop it or
    stand something in for it."""
    arcs = Arcs(layers)
    return arcs.rings(arcs.simplify(tolerance, plane)), arcs.lat, arcs.lon


def _simplify_arcs(arcs, vlat, vlon, tolerances, plane):
    """Each arc (vertex ids, and whether it is a closed ring's, stored without its closing
    vertex) as the ids Douglas-Peucker keeps at its tolerance, its ends fixed; a closed one closed
    again (first == last), split by Douglas-Peucker at its vertex farthest from the first."""
    lines = [np.asarray((*k, k[0]) if closed else k, dtype=np.int64) for k, closed in arcs]
    if not lines:
        return []
    lens = np.array([len(x) for x in lines], dtype=np.int64)
    flat = np.concatenate(lines)
    x, y = (vlon[flat], vlat[flat]) if plane is None else plane(vlat[flat], vlon[flat])
    pts = np.column_stack([np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)])
    starts = np.cumsum(lens) - lens
    keep = np.ones(len(flat), dtype=bool)
    tolerances = np.asarray(tolerances, dtype=np.float64)
    for tol in np.unique(tolerances[tolerances > 0]).tolist():
        which = np.flatnonzero(tolerances == tol)
        mask = _keep_many(pts, starts[which], starts[which] + lens[which] - 1, tol)
        span = np.concatenate([np.arange(s, s + n) for s, n in zip(starts[which], lens[which], strict=True)])
        keep[span] = mask[span]
    return [flat[s : s + n][keep[s : s + n]] for s, n in zip(starts.tolist(), lens.tolist(), strict=True)]


def _units(lat_e7, lon_e7):
    la, lo = np.radians(np.asarray(lat_e7) / 1e7), np.radians(np.asarray(lon_e7) / 1e7)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def sagitta_km(lat0, lon0, lat1, lon1):
    """How far (km) the great-circle arc of each edge (e7 ends) strays from its straight
    latitude/longitude segment, at the middle: the engine reads an edge as the arc, the simplifier
    measures on the segment."""
    m = _units(lat0, lon0) + _units(lat1, lon1)
    m /= np.maximum(np.linalg.norm(m, axis=-1, keepdims=True), 1e-300)
    mid = _units((np.asarray(lat0, np.float64) + lat1) / 2, (np.asarray(lon0, np.float64) + lon1) / 2)
    return np.arccos(np.clip((m * mid).sum(-1), -1.0, 1.0)) * 6371.0088


def refine_great_circle(arcs, kept, max_km):
    """`kept` (Arcs.simplify's) with original vertices put back until no kept edge's great-circle
    arc strays more than `max_km` from its latitude/longitude segment: an edge that does keeps the
    original vertex halfway along it (by position), and again, so the arcs the engine reads stay
    within the simplification's tolerance (plus `max_km`) of the outlines."""
    out = []
    for idx, v in enumerate(kept):
        key = arcs.keys[idx]
        line = np.asarray((*key, key[0]) if arcs.closed[idx] else key, dtype=np.int64)
        if len(v) < 2 or len(v) == len(line):
            out.append(v)
            continue
        mask = np.zeros(len(line), dtype=bool)
        at = 0
        for vid in v.tolist():  # kept is a subsequence of the line
            while line[at] != vid:
                at += 1
            mask[at] = True
            at = min(at + 1, len(line) - 1)
        mask[-1] = True
        while True:
            p = np.flatnonzero(mask)
            a, b = p[:-1], p[1:]
            wide = b - a >= 2
            a, b = a[wide], b[wide]
            if not len(a):
                break
            va, vb = line[a], line[b]
            bad = sagitta_km(arcs.lat[va], arcs.lon[va], arcs.lat[vb], arcs.lon[vb]) > max_km
            if not bad.any():
                break
            mask[(a[bad] + b[bad]) // 2] = True
        out.append(line[mask])
    return out


def distinct(la, lo):
    """How many different corners a ring has."""
    return len(np.unique((np.asarray(la, np.int64) << 32) | (np.asarray(lo, np.int64) & 0xFFFFFFFF)))


def triangle(lat, lon):
    """Three of a ring's corners spanning it (the first, the farthest from it, the farthest from
    the line through those), unsnapped; (None, None) if it has fewer than three distinct."""
    if distinct(lat, lon) < 3:
        return None, None
    y, x = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
    a = 0
    b = int(np.argmax(np.hypot(x - x[a], y - y[a])))
    c = int(np.argmax(np.abs((x[b] - x[a]) * (y - y[a]) - (y[b] - y[a]) * (x - x[a]))))
    if len({a, b, c}) < 3:
        return None, None
    order = sorted((a, b, c))  # in the ring's own order, so its orientation is kept
    return np.asarray(lat)[order].astype(np.int64), np.asarray(lon)[order].astype(np.int64)
