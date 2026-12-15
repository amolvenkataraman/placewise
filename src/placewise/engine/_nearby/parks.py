"""Parks and protected areas: the ones a point is inside (Result.within) and the ones near it,
answered by the compiled engine (crates/placewise-engine, parks.rs); what a name is and how names
fold (case, accents: unicodedata) are decided here and handed to it.

Park packs (usa-parks, can-parks, world-parks: docs/parks.md) carry two kinds of layer:

- outlines: polygon layers named `parks*` (one per tier: parks_national, parks_state ...). A park
  may be several rows (parcels, zones) sharing its `park` id; it is one Place.
- points: `park_points`, parks known only by a point and `radius_km` (a circle of the park's
  area, or 0). They are never `within`, only `near` ("in the area of" at distance 0), because
  a circle is not the park's outline.

Rules (constants: placewise.constants.parks; distances: NearSettings.park_tier1..3):

- names: rows named only by a kind of land ("Open Space", "Unknown Park": GENERIC_NAMES) are never
  within or near; the build leaves them out, packs built before it still have them.
- within: every park whose outline contains the point, most significant first: lower tier first,
  then the smaller park (a preserve inside a national park comes before it).
- near: parks the point is not inside whose outline comes within their tier's near distance
  (tier 4, local parks, never: inside only); point parks whose circle does. Nearest first, at most
  MAX_NEAR, listed after the notable cities. The distance is to the outline (or the circle's
  edge, 0 inside it); outlines give no bearing.
- one park, two packs: a point park with the name or an alias (case, accents and spacing aside) of
  an outline park found for the same point is that park, drawn by an outline pack (world-parks has
  Europe's national parks, eur-parks their outlines), so only the outline answers.
"""

import numpy as np

from placewise.constants import parks as const
from placewise.constants.lookup import COMPASS_POINTS, POLYGON
from placewise.geo import compass, initial_bearing
from placewise.model import Nearby, Place, PlaceKind, Point, Relation

from .._layers import codes, source_of
from ..naming.rules import fold

RADIUS = "radius"  # rule name in Result.sources: within a point park's circle plus its near distance


class Parks:
    """The park layers of a set of packs. Empty (falsy) when none has any."""

    def __init__(self, packs, layers, near_settings, engine):
        self._near = np.zeros(max(const.TIERS) + 1)
        for tier, field in const.NEAR_SETTING.items():
            self._near[tier] = getattr(near_settings, field)
        self.layers, self._engine = layers, engine
        found = {f"{p.name}/{name}": (p, name, layer) for p in packs for name, layer in p.layers.items()}
        self.keys, self._point, park_layers = [], [], []
        for key, point in engine.park_layers():
            pack, name, layer = found[key]
            layers.add(pack, name, _point_place if point else _outline_place)
            self.keys.append(key)
            self._point.append(point)
            park_layers.append(layer)
        self._names = _names(park_layers, self._point)

    def __bool__(self):
        return bool(self.keys)

    def answer(self, lat, lon, near):
        """Per point: (within Places, near Nearbys, {"within": source, "near": source})."""
        lat = np.ascontiguousarray(lat, dtype=np.float64)
        lon = np.ascontiguousarray(lon, dtype=np.float64)
        named, rows, ids = self._names
        (wn, wl, wr), (nn, nl, nr, nk) = self._engine.parks(
            lat, lon, bool(near), self._near.tolist(), named, rows, ids
        )
        # the point parks' bearings, all at once
        point = np.array(self._point, dtype=bool)[nl] if len(nl) else np.zeros(0, dtype=bool)
        deg, words = np.full(len(nl), np.nan), np.full(len(nl), "", dtype=object)
        at = np.flatnonzero(point)
        if len(at):
            q = np.repeat(np.arange(len(lat)), nn)[at]
            plat, plon = np.empty(len(at)), np.empty(len(at))
            for k in np.unique(nl[at]).tolist():
                sel = nl[at] == k
                layer = self.layers.layer(self.keys[k])
                plat[sel], plon[sel] = layer.lat[nr[at][sel]], layer.lon[nr[at][sel]]
            deg[at] = np.atleast_1d(initial_bearing(lat[q], lon[q], plat, plon))
            words[at] = np.atleast_1d(compass(deg[at], COMPASS_POINTS))
        place, source, keys = self.layers.place, self.layers.source, self.keys
        wl, wr, nl, nr, nk = wl.tolist(), wr.tolist(), nl.tolist(), nr.tolist(), nk.tolist()
        point, deg, words = point.tolist(), deg.tolist(), words.tolist()
        out, w0, n0 = [], 0, 0
        for wc, nc in zip(wn.tolist(), nn.tolist(), strict=True):
            if not wc and not nc:
                out.append(((), (), {}))
                continue
            sources = {}
            within = tuple(place(keys[wl[j]], wr[j]) for j in range(w0, w0 + wc))
            if wc:
                sources["within"] = source(keys[wl[w0]], POLYGON)
            nearby = tuple(
                Nearby(place(keys[nl[j]], nr[j]), Relation.NEAR, nk[j], deg[j], words[j])
                if point[j]
                else Nearby(place(keys[nl[j]], nr[j]), Relation.NEAR, nk[j], None, None)
                for j in range(n0, n0 + nc)
            )
            if nc:
                sources["near"] = source(keys[nl[n0]], RADIUS if point[n0] else POLYGON)
            out.append((within, nearby, sources))
            w0, n0 = w0 + wc, n0 + nc
        return out


def _names(layers, point):
    """What parks.rs reads of the names, per layer: whether each row is named (generic_name), and
    the (rows, ids) of the folded names it goes by (an outline's name and aliases, a point park's
    name), with ids shared by equal folded names; only names a point park has can match."""
    vocab = {}
    named, rows, ids = [], [], []
    distinct = [layer.distinct("name") for layer in layers]
    for (values, _), is_point in zip(distinct, point, strict=True):
        if is_point:
            for v in values.tolist():
                vocab.setdefault(_folded(v), len(vocab))
    for layer, (values, inverse), is_point in zip(layers, distinct, point, strict=True):
        values = values.tolist()
        named.append(np.array([not generic_name(v or "") for v in values], dtype=bool)[inverse])
        if is_point:
            by_value = np.array([vocab[_folded(v)] for v in values] or [-1], dtype=np.int64)
        else:
            by_value = np.array(
                [vocab.get(_folded(v), -1) if v else -1 for v in values] or [-1], dtype=np.int64
            )
        name_ids = by_value[inverse] if len(values) else np.zeros(0, dtype=np.int64)
        r = [np.flatnonzero(name_ids >= 0)]
        k = [name_ids[r[0]]]
        if not is_point and "aliases" in layer.fields:
            avalues, ainverse = layer.distinct("aliases")
            for v, text in enumerate(avalues.tolist()):
                found = sorted({vocab[f] for a in text.split("|") if a for f in (_folded(a),) if f in vocab})
                if found:
                    at = np.flatnonzero(ainverse == v)
                    r.append(np.repeat(at, len(found)))
                    k.append(np.tile(np.array(found, dtype=np.int64), len(at)))
        r, k = np.concatenate(r).astype(np.int64), np.concatenate(k).astype(np.int64)
        order = np.argsort(r, kind="stable")
        rows.append(r[order])
        ids.append(k[order])
    return named, rows, ids


def generic_name(name):
    """Whether a park name only says what kind of land it is ("Open Space", "Unknown Park"):
    placewise.constants.parks.GENERIC_NAMES."""
    text = name if name.isascii() else fold(name)  # accents only matter outside ASCII
    return " ".join(text.split()).casefold() in const.GENERIC_NAMES


def label_park(within):
    """The park a label names (docs/naming.md): the most significant park the point is in, if it
    is national or state level and not a national forest or grassland; else None."""
    for park in within:
        if park.tier is None or park.tier > const.LABEL_MAX_TIER:
            return None  # within is most significant first: nothing later qualifies
        if park.codes.get("designation") not in const.LABEL_SKIP_DESIGNATIONS:
            return park
    return None


def _folded(name):
    return " ".join(fold(name or "").split())


def _outline_place(get, layer, row):
    return Place(
        get("park") or get("id"), get("name") or get("id"), PlaceKind.PARK, bbox=layer.bbox(row),
        tier=int(layer.column("tier")[row]), codes=codes(get, "designation", "code", "wikidata"),
        aliases=_aliases(get("aliases")), source=source_of(layer),
    )  # fmt: skip


def _point_place(get, layer, row):
    return Place(
        get("id"), get("name") or get("id"), PlaceKind.PARK,
        point=Point(float(layer.lat[row]), float(layer.lon[row])), tier=int(layer.column("tier")[row]),
        codes=codes(get, "designation", "wikidata"), aliases=_aliases(get("aliases")),
        source=source_of(layer),
    )  # fmt: skip


def _aliases(text):
    return tuple(a for a in (text or "").split("|") if a)
