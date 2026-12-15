"""Parks and protected areas: the ones a point is inside (Result.within) and the ones near it,
answered by the compiled engine (crates/placewise-engine, parks.rs; the label's park rule is
results/label.rs); what a name is and how names fold (case, accents: unicodedata) are decided
here and handed to it, and the Places are made here.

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
from placewise.model import Place, PlaceKind, Point
from placewise.packs import once

from .._layers import codes, source_of
from ..naming.rules import fold


class Parks:
    """The park layers of a set of packs, registered for their Places, and their names as the
    engine reads them (`names`). Empty (falsy) when none has any."""

    def __init__(self, packs, layers, engine):
        found = {f"{p.name}/{name}": (p, name, layer) for p in packs for name, layer in p.layers.items()}
        self.keys, self._point, self._layers = [], [], []
        for key, point in engine.park_layers():
            pack, name, layer = found[key]
            layers.add(pack, name, _point_place if point else _outline_place)
            self.keys.append(key)
            self._point.append(point)
            self._layers.append(layer)

    def __bool__(self):
        return bool(self.keys)

    @once
    def names(self):
        """(named, key_rows, key_ids) per park layer, in the engine's park_layers() order: what
        parks.rs reads of the names (_names)."""
        return _names(self._layers, self._point)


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
