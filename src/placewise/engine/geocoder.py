"""The Geocoder: a point in, the places a person would name out (placewise.model.Result).

The rules, in the order they run (constants in placewise.constants.lookup), all in the compiled
engine (crates/placewise-engine, Engine::results), one call per chunk of points:

1. country and admin1 (_admin), with the worldview order applied;
2. country packs' boundaries: admin1 corrected by their states, provinces or PIN areas (naming);
3. time zones from the zones the packs give their admin units; GeoNames cities: the provisional
   city score, the nearest-city time zone where no polygon answered, notable cities; at sea the
   nautical zone of the longitude;
4. country packs' names: sublocality, locality, city, borough, admin2, postal, regions (naming);
   elsewhere, the town or city outline a point is in, when the world-towns pack is open
   (naming.towns);
   elsewhere the nearest postcode of the world-postal pack (_nearby.postal);
5. the airport the point is at or near, by size and service, and the nearest country far
   offshore;
6. parks the point is within or near, from the park packs (_nearby.parks);
7. the sea or lake a point is on, and the water beside it, when a water pack is open (_nearby.water);
8. notable places near it, when the world-notable pack is open (_nearby.notable);
9. the Results' fields, sources, labels and matches (_results makes the Places and Results).

The settings go to the engine as one placewise._core.LookupSettings; the override hooks run here,
on the Results, as before.

`lookup_many` looks up its points in chunks of constants.lookup.CHUNK_POINTS distinct points
(CHUNK_POINTS_NEAR with `near`) so a batch of any size stays within a bounded amount of memory;
`lookup` is `lookup_many` with one point, so the two always agree. A point given more than once
in a batch (at the same altitude, if any) is looked up once, and its Result (frozen) is shared by
every position that has it. The optional altitude (metres above mean sea level) only decides
whether a point on water is ON it or OVER it (docs/water.md).
"""

import dataclasses
import inspect
import threading

import numpy as np

from placewise import _core
from placewise.config import effective_worldview
from placewise.constants import lookup as const
from placewise.constants import parks as parks_const
from placewise.constants import water as water_const
from placewise.constants.overrides import SOURCE_PREFIX
from placewise.model import CityRule, PlaceKind, Relation, Settings
from placewise.packs import Pack, once, open_pack
from placewise.store.resolve.share_alike import check_packs

from . import _area, _ondemand
from ._admin import Admin
from ._layers import Layers
from ._names import Names
from ._nearby.notable import Notable
from ._nearby.parks import Parks
from ._nearby.postal import WorldPostal
from ._nearby.water import Water
from ._results.build import build as build_results
from ._results.build import compose
from .naming import Naming
from .naming import tables as naming_tables
from .naming.towns import Towns


class Geocoder:
    """Reverse geocoder over one or more packs. For each world layer it needs (countries, admin1,
    cities, airports) it reads the first pack that has it; a missing layer leaves its fields empty.
    Country packs (us, ca, in) name the points in their country (placewise.engine.naming).

    packs: opened Pack objects or pack directories; default: the "world" pack from the store
    (downloaded on first use unless the data mode is locked) and the country packs installed
    beside it; in auto mode (settings.data.mode) the packs a batch or a search needs are fetched
    and attached before it runs (placewise.engine._ondemand). overrides: any object with
    `apply(result, lat, lon) -> Result`, applied last to every answer."""

    def __init__(self, packs=None, settings=None, store=None, overrides=None):
        self.settings = settings or Settings()
        self._store = None  # the store packs come from on demand; None for packs given explicitly
        self._attach_lock = threading.Lock()
        if packs is None:
            if store is None:
                from placewise.store import Store

                store = Store(settings=self.settings.data)
            packs = [
                store.ensure(const.DEFAULT_PACK),
                *_ondemand.installed_packs(store, self.settings.data.share_alike),
            ]
            if callable(getattr(store, "fetch_for", None)):
                self._store = store
        packs = [p if isinstance(p, Pack) else open_pack(p) for p in packs]
        if not packs:
            raise ValueError("a Geocoder needs at least one pack")
        self.overrides = overrides
        # placewise.overrides' engine takes relabel=; a plain `apply(result, lat, lon)` hook works too
        self._overrides_relabel = overrides is not None and _accepts(overrides.apply, "relabel")
        self._use(packs)

    def _use(self, packs):
        """Read `packs`: the layers, admin and every index built on first use start afresh (what
        attaching a pack fetched on demand needs). A share-alike (`-sa`) pack is refused unless
        data.share_alike is set."""
        check_packs(packs, self.settings.data.share_alike)
        self.packs = packs
        # the compiled engine (crates/placewise-engine) over the same packs, memory-mapped once;
        # it makes the Places too (Layers)
        self._engine = _core.Engine([p._core.pack for p in packs], naming_tables())
        self.layers = Layers(packs, self._engine)
        self.admin = Admin(self.layers, self._engine)
        # names in local languages (#14): resolved by the engine, put on the Places here
        self.names = Names(self._engine, self.settings.names)
        self.data_version = "+".join(f"{p.name}-{p.version}" for p in packs)
        for name, attr in vars(type(self)).items():
            if isinstance(attr, once):
                self.__dict__.pop(name, None)

    def __repr__(self):
        return f"<Geocoder {self.data_version}>"

    @once
    def parks(self):
        """The park packs' layers (placewise.engine._nearby.parks), or None when no pack has any."""
        return Parks(self.packs, self.layers, self._engine) or None

    @once
    def water(self):
        """The water layers (placewise.engine._nearby.water); falsy when no pack has them."""
        return Water(self.packs, self.layers, self._engine)

    @once
    def notable(self):
        """The world-notable pack's layer (placewise.engine._nearby.notable), or None when no pack
        has it."""
        return Notable(self.packs, self.layers, self._engine) or None

    @once
    def postal(self):
        """The world-postal pack's postcodes (placewise.engine._nearby.postal), or None when no pack
        has them."""
        return WorldPostal(self.packs, self.layers, self._engine) or None

    @once
    def naming(self):
        """The country packs' rules; they need the GeoNames cities beside them."""
        return Naming(self.packs, self.layers) if self.layers.has(const.CITIES) else None

    @once
    def towns(self):
        """The world-towns outlines (placewise.engine.naming.towns), or None when no pack has them."""
        return Towns(self.packs, self.layers, self.admin, self.layers.has(const.CITIES)) or None

    @once
    def search(self):
        """Forward search over these packs (placewise.search.Search)."""
        from placewise.search import Search

        return Search(self)

    # -- public API -------------------------------------------------------------------------------

    def find(self, text, **options):
        """Places named `text`, best first (placewise.search.find has the options; `languages`
        names them as lookup does)."""
        _ondemand.before_search(self, text, options)
        return self.search.find(text, **options)

    def get(self, ident, **options):
        """The Entity with placewise id `ident` (placewise.search.get; `languages` as lookup)."""
        return self.search.get(ident, **options)

    def outline(self, ident, simplify_m=None):
        """The outline of the place with id `ident` as a GeoJSON geometry dict ((lon, lat) order,
        holes under their rings; simplify_m: within that many metres), or None for a place known
        only as a point; KeyError for an unknown id."""
        entity = self.get(ident, geometry=True)
        return entity.outline.to_geojson(simplify_m) if entity.outline is not None else None

    def lookup(self, lat, lon, *, worldview=None, near=True, altitude_m=None, languages=None):
        """The Result for one point (WGS84 degrees). `altitude_m`, metres above mean sea level
        (None: unknown), turns "On Lake Ontario" into "Over Lake Ontario" from 100 m above the
        water (placewise.constants.water.OVER_HEIGHT_M); nothing else depends on it. `languages`:
        how places are named, `local` or BCP-47 tags in order (None: settings.names.languages,
        default ["local"]; docs/naming.md, "Names in local languages")."""
        return self.lookup_many(
            [lat], [lon], worldview=worldview, near=near, altitude_m=altitude_m, languages=languages
        )[0]

    def lookup_many(self, lats, lons, *, worldview=None, near=True, altitude_m=None, languages=None):
        """Results for many points, one per point, in order. Vectorised: much faster per point.
        Exactly repeated points (at the same altitude) are looked up once and share one Result.
        `altitude_m`: None, one altitude for every point, or one per point (NaN: unknown);
        `languages` as lookup."""
        prefs = self.names.prefs(languages)
        _ondemand.before_lookup(self, lats, lons, worldview)
        return self._lookup(lats, lons, worldview, near, everything=True, altitude=altitude_m, prefs=prefs)

    def lookup_area(self, south=None, west=None, north=None, east=None, *, polygon=None, worldview=None,
                    near=True, languages=None):  # fmt: skip
        """The AreaResult for a box (WGS84 degrees, edges included; west > east crosses the
        antimeridian) or a `polygon` (GeoJSON, or [lon, lat] rings): each field as `lookup` has it
        at every point of the area, or empty and named in `straddles` (docs/area-lookup.md)."""
        area = _area.one(south, west, north, east, polygon)
        return self.lookup_area_many([area], worldview=worldview, near=near, languages=languages)[0]

    def lookup_area_many(self, areas, *, worldview=None, near=True, languages=None):
        """AreaResults for many areas, in order: each a (south, west, north, east) box or a
        polygon as `lookup_area` takes it."""
        return _area.lookup_area_many(self, areas, worldview, near, languages)

    def _lookup_places(self, lats, lons, *, worldview=None, languages=None):
        """Results whose country, admin1 ... postal and regions are as lookup_many(near=False) has
        them, without airport or water, the time zone only as the nearest city has it, and parks
        (`within`) only when an override rule could read them to set the city. Forward search's
        context: it skips the water step, whose shore index takes seconds to build on first use."""
        return self._lookup(lats, lons, worldview, False, everything=False, prefs=self.names.prefs(languages))

    def _lookup(self, lats, lons, worldview, near, everything, altitude=None, prefs=None):
        lat = np.asarray(lats, dtype=np.float64).ravel()
        lon = np.asarray(lons, dtype=np.float64).ravel()
        if lat.shape != lon.shape:
            raise ValueError(f"{len(lat)} latitudes but {len(lon)} longitudes")
        alt = _altitudes(altitude, len(lat))
        bad = ~(np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) <= 90) & (np.abs(lon) <= 180))
        if bad.any():
            i = int(np.flatnonzero(bad)[0])
            raise ValueError(f"point {i} ({lat[i]}, {lon[i]}) is not a valid WGS84 latitude/longitude")
        order, locked = self._order(worldview)
        if not len(lat):
            return []
        first, inverse = _repeats(lat, lon, alt)
        if first is not None:  # each distinct point once, in order of first appearance
            unique = self._lookup(
                lat[first], lon[first], worldview, near, everything, None if alt is None else alt[first],
                prefs,
            )  # fmt: skip
            return [unique[i] for i in inverse.tolist()]
        chunk = self._chunk_points(near, everything)
        if len(lat) > chunk:  # bounded memory: the steps' arrays grow with the points looked up at once
            results = []
            for start in range(0, len(lat), chunk):
                part = slice(start, start + chunk)
                results += self._run(lat[part], lon[part], None if alt is None else alt[part], order, locked,
                                     near, everything, prefs)  # fmt: skip
            return results
        return self._run(lat, lon, alt, order, locked, near, everything, prefs)

    def _chunk_points(self, near, everything):
        """How many distinct points one pass of the steps takes (constants.lookup.CHUNK_POINTS)."""
        return const.CHUNK_POINTS_NEAR if near and everything else const.CHUNK_POINTS

    def _run(self, lat, lon, alt, order, locked, near, everything, prefs=None):
        """The Results of distinct, valid points, in one pass of the steps."""
        prefs = prefs if prefs is not None else self.names.prefs()
        parks = (everything or self._rules_read_parks) and self.parks is not None
        found = self._engine.results(
            np.ascontiguousarray(lat, dtype=np.float64), np.ascontiguousarray(lon, dtype=np.float64),
            None if alt is None else np.ascontiguousarray(alt, dtype=np.float64), list(order), bool(near),
            bool(everything), bool(parks), self._lookup_settings, self.parks.names if parks else None,
            prefs,
        )  # fmt: skip
        self._registered()
        results = build_results(self, lat, lon, found, locked, prefs)
        if self.overrides is not None:
            apply = self.overrides.apply
            extra = {"relabel": self._relabel} if self._overrides_relabel else {}
            results = [
                apply(r, x, y, **extra) for r, x, y in zip(results, lat.tolist(), lon.tolist(), strict=True)
            ]
            if alt is not None:
                results = _in_flight(results, alt)
        return results

    def _registered(self):
        """Every layer the engine may answer registered (Layers.add), for its key and source."""
        for name in ("naming", "towns", "postal", "parks", "water", "notable"):
            getattr(self, name)

    @once
    def _lookup_settings(self):
        """The settings the engine reads (placewise._core.LookupSettings): the label, how far
        `near` looks for cities, the airports' reach (an override Tune rule for the whole kind
        sets every airport's), the parks' near distance per tier."""
        ns, label = self.settings.near, self.settings.label
        reach, large = self._near_km(PlaceKind.AIRPORT), ns.airport_large
        if self._kind_tuning(PlaceKind.AIRPORT) is not None:  # a Tune rule: every airport's reach
            large = reach
        tier_km = [0.0] * (max(parks_const.TIERS) + 1)
        for tier, field in parks_const.NEAR_SETTING.items():
            tier_km[tier] = float(getattr(ns, field))
        return _core.LookupSettings(
            label_style=label.style, label_template=label.template, label_parks=bool(label.parks),
            near_km=float(self._near_km(PlaceKind.LOCALITY)),
            k_notable=max(const.NOTABLE_CANDIDATES, ns.max_near + 1), max_near=int(ns.max_near),
            airport=(float(reach), float(large), bool(ns.airport_scheduled)), park_tier_km=tier_km,
        )  # fmt: skip

    # -- worldview, settings, overrides -------------------------------------------------------------

    @once
    def _rules_read_parks(self):
        """Whether the overrides could set a city from the parks a point is in: a city rule (its
        area may name a park), or a hook whose rules can't be seen."""
        if self.overrides is None:
            return False
        rules = getattr(self.overrides, "rules", None)
        return rules is None or any(isinstance(r, CityRule) for r in rules)

    def _order(self, worldview):
        """(order, locked): the request's spelling normalised ("xa", "XAA" -> "XA"), then the
        operator lock applied by placewise.config.effective_worldview, as the server does."""
        wv = self.admin.worldviews
        norm = wv.normalise if wv is not None else _plain_order
        requested = norm(worldview) if worldview is not None else None
        order, locked = effective_worldview(self.settings, requested)
        return norm(order), locked

    def _near_km(self, kind):
        """How far `near` / `airport` search for a kind: the settings (for airports, the medium and
        small ones' reach), unless an override Tune rule for the whole kind sets near_km (then the
        reach of every airport; per-place near_km can only narrow; the engine applies it)."""
        default = (
            self.settings.near.airport if kind == PlaceKind.AIRPORT else self.settings.near.notable_rural
        )
        tuned = self._kind_tuning(kind)
        return default if tuned is None else tuned

    def _kind_tuning(self, kind):
        """The near_km an override Tune rule sets for the whole kind, or None."""
        tuning = getattr(self.overrides, "tuning", None)
        return None if tuning is None else tuning(kind=kind).get("near_km")

    def _relabel(self, result):
        """The label recomposed from a Result's fields, for the override engine after a rename."""
        if result.country is None and result.admin1 is None:
            return result.label  # offshore labels name a reference place, not the result's fields
        return compose(self.settings.label, result)


def _in_flight(results, altitude):
    """`results` with the water bodies the overrides added (whose surface isn't known) OVER where
    the altitude is constants.water.AIRBORNE_M or more; the labels don't name them, so they stay."""
    out = list(results)
    for i in np.flatnonzero(altitude >= water_const.AIRBORNE_M).tolist():
        r = out[i]
        w = r.water
        added = r.sources.get("water", "").startswith(SOURCE_PREFIX)
        if added and w is not None and w.relation == Relation.ON:
            out[i] = dataclasses.replace(r, water=dataclasses.replace(w, relation=Relation.OVER))
    return out


def _altitudes(altitude, n):
    """The altitudes as n float64s (NaN: unknown), or None when none is given."""
    if altitude is None:
        return None
    alt = np.asarray(altitude, dtype=np.float64)
    if alt.ndim == 0:
        alt = np.full(n, float(alt))
    alt = alt.ravel()
    if len(alt) != n:
        raise ValueError(f"{n} points but {len(alt)} altitudes")
    if np.isinf(alt).any():
        i = int(np.flatnonzero(np.isinf(alt))[0])
        raise ValueError(f"altitude {i} ({alt[i]}) is not a number of metres")
    known = ~np.isnan(alt)
    if not known.any():
        return None
    return np.where(known, alt, np.nan)  # one NaN, so repeated points with unknown altitude match


def _repeats(lat, lon, alt=None):
    """(first, inverse) when some points repeat exactly (bit for bit: -0.0 is not 0.0), at the
    same altitude when altitudes are given: the position of each distinct point's first
    appearance, in order, and the distinct point of every point; (None, None) when none repeats."""
    if len(lat) < 2:
        return None, None
    bits = np.stack([lat, lon] if alt is None else [lat, lon, alt], axis=1).view(np.int64)
    _, first, inverse = np.unique(bits, axis=0, return_index=True, return_inverse=True)
    if len(first) == len(lat):
        return None, None
    order = np.argsort(first)
    rank = np.empty(len(order), dtype=np.int64)
    rank[order] = np.arange(len(order))
    return first[order], rank[inverse.ravel()]


def _accepts(func, name):
    try:
        return name in inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False


def _plain_order(order):
    return (order,) if isinstance(order, str) else tuple(order)
