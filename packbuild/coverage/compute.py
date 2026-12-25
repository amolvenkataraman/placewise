"""Coverage of a set of packs: every metric of packbuild.coverage.metrics, per country, coverage key
(packbuild.coverage.layers) and worldview.

The cells (packbuild.coverage.grid) are read once, a batch at a time, so memory stays bounded at
any block size. Per batch:

1. the engine's own country answer (placewise.engine Admin: the containing country polygon, else
   the nearest within 12 nmi; country packs' states at coarse borders; disputed areas), and its
   admin1 for the world admin1 layer;
2. every spatial layer's feature at each cell (bounding-box culled);
3. the de facto sums; then, per worldview, only the cells whose country or presence differs from
   de facto are moved, so 30-odd views cost little more than one;
4. each reference's answer beside the packs'.

Feature counts read the layers' columns once. A feature's country: its `country` column, else its
national pack's country, else its admin0 unit (`adm0_a3`), else the country polygon at its point
(points) or its bounding box's centre (polygons); "" when none. Its admin-1, needed only in the
countries the language policy splits by region and never for a country itself: its own id in the
world admin1 layer, else the world admin1 polygon of its country at the same point.

A name is in a **local** language when its tag is in the local-use list of the feature's place in
placewise-data's language policy (packbuild.languages: its admin-1's list where the policy has one,
else its country's; tags match as packbuild.languages.matches says), or when the field is itself
tagged `local` (a builder's own local-language name).
"""

import logging
import time
from dataclasses import dataclass

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.constants.countries.countries import BY_ALPHA3
from placewise.engine import Geocoder
from placewise.model import DataSettings, Settings

from .. import languages as policy_mod
from . import layers
from .metrics import Agreement, Sums, feature_shares

log = logging.getLogger(__name__)
DE_FACTO = lookup_const.DE_FACTO


@dataclass
class Source:
    """One spatial pack layer: the keys it answers and, per feature, which of them it carries."""

    name: str  # "<pack>/<layer>"
    layer: object
    spec: layers.Spec
    keys: list  # indexes into the report's key list (Coverage.keys)
    carries: np.ndarray  # (features, len(keys)) bool
    view_only: np.ndarray  # per feature: "" or the only view that shows it
    box: tuple | None  # (south, west, north, east) of the whole layer, None: anywhere


class Coverage:
    """`specs` overrides layers.spec for the `<pack>/<layer>` names it lists; `keys_of(name, spec,
    language)` gives the coverage keys a layer's presence feeds (default: the one key
    (spec.layer, spec.level, language)), so a comparison can keep sources apart in keys of their
    own and still have their union (packbuild.osm.measure)."""

    def __init__(self, packs, views=None, policy=None, specs=None, keys_of=None):
        """`policy`: the language policy (packbuild.languages.Policy); default: datasets/languages."""
        self.packs = list(packs)
        self.specs = dict(specs or {})
        self.keys_of = keys_of or (lambda name, spec, language: [(spec.layer, spec.level, language)])
        # the packs to measure are the caller's own choice, share-alike (-sa) ones included
        self.geo = Geocoder(packs=self.packs, settings=Settings(data=DataSettings(share_alike=True)))
        self.admin = self.geo.admin
        self.wv = self.admin.worldviews
        if self.wv is None:
            raise ValueError("coverage needs the world pack (its countries layer)")
        self.world = next(p for p in self.packs if lookup_const.COUNTRIES in p)
        # groups: the distinct country codes the engine reports (ISO alpha-2, else Natural Earth's)
        self.codes = sorted(set(self.wv.code))
        group_of = {c: i for i, c in enumerate(self.codes)}
        self.group_of_row = np.array([group_of[c] for c in self.wv.code], dtype=np.int64)
        self.views = [DE_FACTO, *(v.upper() for v in (views if views is not None else self.wv.available))]
        self.policy = policy if policy is not None else policy_mod.Policy.load()
        self.features = {}  # "<pack>/<layer>" -> (country, spec, admin-1 id or None), per feature
        self.keys, self.key_from, self.sources = [], {}, []
        self._admin1 = None  # the world admin1 Source, answered by the engine
        self._build_sources()
        self.references = [r for r in layers.REFERENCES if self._layer(r.layer) is not None]

    # -- layers -----------------------------------------------------------------------------------

    def _layer(self, name):
        pack, _, layer = name.partition("/")
        for p in self.packs:
            if p.name == pack and layer in p:
                return p[layer]
        return None

    def _key(self, layer, level, language, source):
        k = (layer, level, language)
        if k not in self.key_from:
            self.key_from[k] = []
            self.keys.append(k)
        if source not in self.key_from[k]:
            self.key_from[k].append(source)
        return k

    def _build_sources(self):
        for pack in self.packs:
            for layer in pack:
                name = f"{pack.name}/{layer.name}"
                spec = self.specs.get(name) or layers.spec(pack.name, layer)
                country = self.feature_country(pack, layer)
                admin1 = self.feature_admin1(pack, layer, country, spec)
                self.features[name] = (country, spec, admin1)
                if not spec.spatial or not layer.count:
                    continue
                names = self.names_of(layer, spec, country, admin1)
                keys, carries = [], []
                drawn = layers.modelled(layer, spec)
                if drawn is not None:
                    keys.append(self._key(layers.MODELLED + spec.layer, None, layers.ANY, name))
                    carries.append(drawn)
                for language in (layers.ANY, *names):
                    has = np.ones(layer.count, dtype=bool) if language == layers.ANY else names[language]
                    has = has if drawn is None else has & ~drawn
                    for key in self.keys_of(name, spec, language):
                        keys.append(self._key(*key, name))
                        carries.append(has)
                for what, has in layers.official(layer).items():
                    keys.append(self._key(what, None, layers.ANY, name))
                    carries.append(has)
                view_only = np.full(layer.count, "", dtype=object)
                for f, view in layers.VIEW_ONLY.items():
                    if f in layer.fields:
                        view_only[np.asarray(layer.column(f), dtype=bool)] = view
                box = None
                if layer.kind == "polygon" and pack.name != lookup_const.DEFAULT_PACK:
                    b = layer.bboxes()
                    box = (b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max())
                    if (b[:, 1] > b[:, 3]).any():  # crosses the antimeridian: no culling
                        box = None
                source = Source(name, layer, spec, keys, np.column_stack(carries), view_only, box)
                self.sources.append(source)
                if name == "world/admin1":
                    self._admin1 = source
        self.keys.sort(key=layers.key_order)
        index = {k: i for i, k in enumerate(self.keys)}
        for s in self.sources:
            s.keys = [index[k] for k in s.keys]

    def feature_country(self, pack, layer):
        """Each feature's country code ("" for none); see the module docstring."""
        n = layer.count
        out = np.full(n, "", dtype=object)
        if pack.name == lookup_const.DEFAULT_PACK and layer.name == lookup_const.COUNTRIES:
            return np.array(self.wv.code, dtype=object)
        if "country" in layer.fields and layer.fields["country"] == "str":
            out[:] = [c or "" for c in layer.column("country")]
        national = BY_ALPHA3.get(pack.name.split("-")[0].upper())
        if national is not None:
            out[out == ""] = national.alpha2
        if "adm0_a3" in layer.fields:
            todo = np.flatnonzero(out == "")
            adm0 = layer.column("adm0_a3")
            for i in todo:
                row = self.wv.row_of_adm0.get(adm0[i])
                out[i] = self.wv.code[self.wv.de_facto_row[row]] if row is not None else ""
        todo = np.flatnonzero(out == "")
        if len(todo):
            if layer.kind == "point":
                lat, lon = np.asarray(layer.lat)[todo], np.asarray(layer.lon)[todo]
            else:
                b = np.asarray(layer.bboxes())[todo]
                lat, lon = (b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2
            rows = np.atleast_1d(self.admin.countries.query(lat, lon)).astype(np.int64)
            hit = rows >= 0
            out[todo[hit]] = [self.wv.code[self.wv.de_facto_row[r]] for r in rows[hit]]
        return out

    def feature_admin1(self, pack, layer, country, spec):
        """Each feature's world admin-1 id where its country is one the language policy splits by
        region, None elsewhere and for countries themselves (module docstring)."""
        n = layer.count
        out = np.full(n, None, dtype=object)
        if spec.layer == layers.ADMIN and spec.level == 0:
            return out
        if pack is self.world and layer.name == lookup_const.ADMIN1:
            return np.array(layer.column("id"), dtype=object)
        todo = np.flatnonzero(np.isin(country, list(self.policy.subdivided)))
        if not len(todo):
            return out
        if layer.kind == "point":
            lat, lon = np.asarray(layer.lat)[todo], np.asarray(layer.lon)[todo]
        else:
            b = np.asarray(layer.bboxes())[todo]
            lat, lon = (b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2
        rows = np.atleast_1d(self.admin.admin1.query(lat, lon)).astype(np.int64)
        ids, owners = self._admin1_ids()
        hit = (rows >= 0) & (owners[np.maximum(rows, 0)] == country[todo])
        out[todo[hit]] = ids[rows[hit]]
        return out

    def _admin1_ids(self):
        if "_a1ids" not in self.__dict__:
            a1 = self.admin.admin1
            self._a1ids = (
                np.array(a1.column("id"), dtype=object),
                np.array([c or "" for c in a1.column("country")], dtype=object),
            )
        return self._a1ids

    def names_of(self, layer, spec, country, admin1=None):
        """{language: per-feature bool} for the layer's name fields, and `local` (module docstring
        of packbuild.coverage.layers): a name whose tag is in the local-use list of the feature's
        admin-1 (`admin1`, per feature, None for none) or country."""
        tags = {}
        for f, tag in spec.names.items():
            if f in layer.fields:
                has = layers.filled(layer, f)
                tags[tag] = tags[tag] | has if tag in tags else has
        local = tags.get(layers.LOCAL, np.zeros(layer.count, dtype=bool)).copy()
        places = list(zip(country, admin1 if admin1 is not None else [None] * len(country), strict=True))
        for tag, has in tags.items():
            if tag == layers.LOCAL:
                continue
            known = {p: self.policy.is_local(tag, *p) for p in set(places)}
            local |= has & np.array([known[p] for p in places], dtype=bool)
        if spec.one_name and "name" in layer.fields:
            local |= layers.filled(layer, "name") & np.isin(country, list(policy_mod.ONE_NAME_COUNTRIES))
        tags[layers.LOCAL] = local
        return tags

    # -- cells ------------------------------------------------------------------------------------

    def run(self, batches):
        """Accumulate every batch of cells; returns self."""
        nk, ng = len(self.keys), len(self.codes)
        self.pop = {v: Sums(ng, nk) for v in self.views}  # de facto: totals; others: deltas
        self.area = {v: Sums(ng, nk) for v in self.views}
        self.agreement = {r.name: Agreement(1) for r in self.references}
        self.cells = 0
        started = time.monotonic()
        for cells in batches:
            if len(cells):
                self._batch(cells)
                self.cells += len(cells)
            log.info("%d cells, %.0f s", self.cells, time.monotonic() - started)
        for v in self.views[1:]:
            for sums in (self.pop, self.area):
                sums[v].total += sums[DE_FACTO].total
                sums[v].present += sums[DE_FACTO].present
        return self

    def _batch(self, cells):
        lat, lon = cells.lat, cells.lon
        a = {}
        self.admin.answer(a, lat, lon, (DE_FACTO,))
        rows = a["view"]
        hits = {s.name: self._hits(s, lat, lon, a) for s in self.sources}
        sensitive = np.zeros(len(lat), dtype=bool)
        for s in self.sources:
            if (s.view_only != "").any():
                h = hits[s.name]
                sensitive |= (h >= 0) & (s.view_only[np.maximum(h, 0)] != "")
        presence = self._presence(DE_FACTO, rows, hits)
        group = np.where(rows >= 0, self.group_of_row[np.maximum(rows, 0)], -1)
        self.pop[DE_FACTO].add(group, cells.population, presence)
        self.area[DE_FACTO].add(group, cells.area, presence)
        for view in self.views[1:]:
            vrows, _ = self.wv.answer((view, DE_FACTO), a["cidx"], a["area"])
            moved = np.flatnonzero((vrows != rows) | sensitive)
            if not len(moved):
                continue
            sub = {k: h[moved] for k, h in hits.items()}
            vgroup = np.where(vrows[moved] >= 0, self.group_of_row[np.maximum(vrows[moved], 0)], -1)
            vpresence = self._presence(view, vrows[moved], sub)
            for sums, w in ((self.pop[view], cells.population), (self.area[view], cells.area)):
                sums.subtract(group[moved], w[moved], presence[moved])
                sums.add(vgroup, w[moved], vpresence)
        weights = np.column_stack([cells.population, cells.area, np.ones(len(lat))])
        for r in self.references:
            self._agree(r, a, rows, hits, weights)

    def _hits(self, s, lat, lon, a):
        """The feature of source `s` answering each cell, -1 for none."""
        if s is self._admin1:  # the engine's, but only an admin1 of the cell's own country polygon
            aidx = a["aidx"]
            own = (aidx >= 0) & (self.admin.admin1_country[np.maximum(aidx, 0)] == a["cidx"])
            return np.where(own, aidx, -1)
        out = np.full(len(lat), -1, dtype=np.int64)
        todo = np.arange(len(lat))
        if s.box is not None:
            south, west, north, east = s.box
            todo = np.flatnonzero((lat >= south) & (lat <= north) & (lon >= west) & (lon <= east))
        if not len(todo):
            return out
        layer = s.layer
        if layer.kind == "polygon":
            out[todo] = np.atleast_1d(layer.query(lat[todo], lon[todo]))
            return out
        reach = s.spec.reach_km
        if reach is None:
            return out
        if isinstance(reach, str):
            per = np.asarray(layer.column(reach), dtype=np.float64)
            idx, dist = layer.nearest(lat[todo], lon[todo], k=1, max_km=float(np.nanmax(per)))
            idx, dist = np.atleast_1d(idx), np.atleast_1d(dist)
            ok = (idx >= 0) & (dist <= per[np.maximum(idx, 0)])
        else:
            idx, dist = layer.nearest(lat[todo], lon[todo], k=1, max_km=float(reach))
            idx = np.atleast_1d(idx)
            ok = idx >= 0
        out[todo[ok]] = idx[ok]
        return out

    def _presence(self, view, rows, hits):
        """(cells, keys) bool: the keys answered at each cell under `view`."""
        out = np.zeros((len(rows), len(self.keys)), dtype=bool)
        for s in self.sources:
            h = hits[s.name]
            ok = h >= 0
            if s.spec.level == 0:  # the country is the engine's, under this view
                ok = rows >= 0
                h = np.where(ok, rows, -1)
            shown = s.view_only[np.maximum(h, 0)]
            ok &= (shown == "") | (shown == view)
            carried = s.carries[np.maximum(h, 0)] & ok[:, None]
            out[:, s.keys] |= carried
        return out

    def _agree(self, r, a, rows, hits, weights):
        source = next(s for s in self.sources if s.name == r.layer)
        h = hits[source.name]
        ok = (h >= 0) & (source.view_only[np.maximum(h, 0)] == "")
        ref = np.full(len(h), None, dtype=object)
        if ok.any():
            keys = self._ref_keys(r, source)
            ref[ok] = keys[h[ok]]
        if r.subject == "admin1":
            ids = self._admin1_keys()
            aidx = a["aidx"]
            sub = np.where(aidx >= 0, ids[np.maximum(aidx, 0)], None)
        else:
            codes = np.array(self.wv.code, dtype=object)
            sub = np.where(rows >= 0, codes[np.maximum(rows, 0)], None)
        self.agreement[r.name].add(np.zeros(len(h), dtype=np.int64), weights, sub, ref)

    def _ref_keys(self, r, source):
        """Each reference feature's key (an object array)."""
        cache = self.__dict__.setdefault("_ref_cache", {})
        if r.name not in cache:
            layer = source.layer
            cols = {f: layer.column(f) for f in layer.fields}
            keys = [r.key({f: c[i] for f, c in cols.items()}) for i in range(layer.count)]
            cache[r.name] = np.array(keys, dtype=object)
        return cache[r.name]

    def _admin1_keys(self):
        if "_a1" not in self.__dict__:
            self._a1 = np.array([layers.admin1_key(i) for i in self.admin.admin1.column("id")], dtype=object)
        return self._a1

    # -- features ---------------------------------------------------------------------------------

    def feature_counts(self):
        """{"<pack>/<layer>": {"layer": .., "level": .., "attributes": {attribute: shares}}}, shares
        as metrics.feature_shares gives them."""
        out = {}
        for pack in self.packs:
            for layer in pack:
                name = f"{pack.name}/{layer.name}"
                country, spec, admin1 = self.features[name]
                attrs = {}
                names = self.names_of(layer, spec, country, admin1)
                for tag, has in names.items():
                    if tag != layers.LOCAL or len(names) > 1:
                        attrs[f"name:{tag}"] = feature_shares(country, has)
                for attr, fields in layers.ATTRIBUTES.items():
                    present = [f for f in fields if f in layer.fields]
                    if present:
                        has = np.zeros(layer.count, dtype=bool)
                        for f in present:
                            has |= layers.filled(layer, f, positive=attr == "population")
                        attrs[attr] = feature_shares(country, has)
                out[name] = {
                    "layer": spec.layer,
                    "level": spec.level,
                    "features": layer.count,
                    "attributes": attrs,
                }
        return out
