"""Interim map geometry: GeoJSON of a few polygon layers, made by the Python engine from the served
packs, until the wasm engine emits vector tiles (#17, docs/sandbox-rendering.md, option 2).

    GET /interim/geojson/<layer>.json   countries, admin1 or worldviews as one FeatureCollection

Each layer is simplified once (to a tolerance that keeps borders readable at the zooms the decision
register focuses on), carries its labels and every `adm0_a3_<view>` field (so a worldview switch is
a paint change in the page), and is kept in memory after the first request. MapLibre tiles it in the
page with geojson-vt (option 1 of the spike): heavier than engine MVT, but it needs nothing beyond
the packs.
"""

import gzip
import json
import threading

from placewise.io.geojson import outline_geometry
from placewise.model import Outline
from placewise.packs import open_pack

INTERIM_PREFIX = "/interim/geojson/"
# layer: Douglas-Peucker tolerance in metres; disputed areas are small and the point of the map
INTERIM_LAYERS = {"countries": 1_000, "admin1": 2_000, "worldviews": 100}
_KEEP = ("id", "name", "adm0_a3", "country", "type", "note")
_VIEW_PREFIX = "adm0_a3_"


class InterimLayers:
    """GeoJSON bodies of INTERIM_LAYERS from whichever served pack holds each, made on demand."""

    def __init__(self, pack_paths):
        self._paths = list(pack_paths)
        self._made = {}
        self._zipped = {}
        self._packs = None
        self._lock = threading.Lock()

    def available(self):
        """The interim layers some served pack holds, in drawing order."""
        held = self._held()
        return [name for name in INTERIM_LAYERS if name in held]

    def body(self, name):
        """The layer's GeoJSON as bytes, or None when it isn't an interim layer or isn't served."""
        if name not in INTERIM_LAYERS:
            return None
        with self._lock:  # one build per layer, however many tabs ask at once
            if name not in self._made:
                pack = self._held().get(name)
                held = pack is not None
                self._made[name] = _feature_collection(pack[name], INTERIM_LAYERS[name]) if held else None
            return self._made[name]

    def gzipped(self, name):
        """`body(name)` gzipped (made once), or None as body."""
        body = self.body(name)
        if body is None:
            return None
        with self._lock:
            if name not in self._zipped:
                self._zipped[name] = gzip.compress(body, compresslevel=6, mtime=0)
            return self._zipped[name]

    def warm(self):
        """Make every available layer now (the CLI does it in a thread, before the first page)."""
        for name in self.available():
            self.gzipped(name)

    def _held(self):
        if self._packs is not None:
            return self._packs
        held = {}
        for path in self._paths:
            pack = open_pack(path)
            for name in INTERIM_LAYERS:
                if name in pack.layers and pack[name].kind == "polygon":
                    held.setdefault(name, pack)
        self._packs = held
        return held


def _feature_collection(layer, simplify_m):
    features = []
    for i in range(len(layer)):
        feature = layer.feature(i)
        props = {k: v for k, v in feature.properties.items() if v is not None and _kept(k)}
        outline = Outline(tuple(r for o in feature.outlines for r in o.rings))
        geometry = outline_geometry(outline, simplify_m)
        features.append({"type": "Feature", "geometry": geometry, "properties": props})
    return json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")).encode()


def _kept(field):
    return field in _KEEP or field.startswith(_VIEW_PREFIX)
