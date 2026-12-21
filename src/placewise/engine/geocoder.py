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
   elsewhere the nearest postcode of the world-postal pack (postal.rs);
5. the airport the point is at or near, by size and service, and the nearest country far
   offshore;
6. parks the point is within or near, from the park packs (parks.rs);
7. the sea or lake a point is on, and the water beside it, when a water pack is open (water.rs);
8. notable places near it, when the world-notable pack is open (notable.rs);
9. the Results' fields, sources, labels and matches (_results makes the Places and Results).

The settings go to the engine as one placewise._core.LookupSettings; the override hooks run here,
on the Results, as before.

`lookup_many` looks up its points in passes of at most 50,000 distinct points (10,000 with `near`:
crates/placewise, points.rs) so a batch of any size stays within a bounded amount of memory;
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
from placewise.model import CityRule, LabelPart, PlaceKind, Relation
from placewise.model.geometry import box_or_polygon
from placewise.packs import Pack, once, open_pack
from placewise.store.resolve.share_alike import check_packs

from . import _area, _ondemand
from ._admin import Admin
from ._layers import Layers
from ._names import Names
from ._results.build import build as build_results
from ._results.build import compose
from .naming import tables as naming_tables


def _world_first(packs):
    """`packs` with the world pack first, as the core's `world_first` (crates/placewise-engine) has
    them: the pack called "world", else the first with countries; the others in the order given."""
    named = (i for i, p in enumerate(packs) if p.name == const.DEFAULT_PACK)
    countries = (i for i, p in enumerate(packs) if const.COUNTRIES in p)
    i = next(named, next(countries, 0))
    return [packs[i], *packs[:i], *packs[i + 1 :]]


class Geocoder:
    """Reverse geocoder over one or more packs. For each world layer it needs (countries, admin1,
    cities, airports) it reads the first pack that has it; a missing layer leaves its fields empty.
    Country packs (us, ca, in) name the points in their country (crates/placewise-engine, naming/).

    packs: opened Pack objects or pack paths, in any order (the world pack is read first, the
    others in the order given); default: the "world" pack from the store
    (downloaded on first use unless the data mode is locked) and the packs installed beside it
    (country packs, and the regional and names packs of its release); in auto mode
    (settings.data.mode) the packs a batch or a search needs are fetched and attached before it
    runs (placewise.engine._ondemand). overrides: any object with
    `apply(result, lat, lon) -> Result`, applied last to every answer; its optional `area_effects`
    tells area lookups which fields it changes, and where (docs/area-lookup.md, "Override hooks").
    settings: default: the user's, from placewise.toml and the environment (placewise.load_settings);
    `Settings()` is the shipped defaults whatever those say."""

    def __init__(self, packs=None, settings=None, store=None, overrides=None):
        if settings is None:
            from placewise.config import load_settings

            settings = load_settings()
        self.settings = settings
        self._store = None  # the store packs come from on demand; None for packs given explicitly
        self._attach_lock = threading.Lock()
        if packs is None:
            if store is None:
                from placewise.store import Store

                store = Store(settings=self.settings.data)
            world = store.ensure(const.DEFAULT_PACK)
            packs = [world, *_ondemand.installed_packs(store, self.settings.data.share_alike, world)]
            if callable(getattr(store, "fetch_for", None)):
                self._store = store
        packs = [p if isinstance(p, Pack) else open_pack(p) for p in packs]
        if not packs:
            raise ValueError("a Geocoder needs at least one pack")
        self.overrides = self._overrides_given = overrides
        # placewise.overrides' engine takes relabel=; a plain `apply(result, lat, lon)` hook works too
        self._overrides_relabel = overrides is not None and _accepts(overrides.apply, "relabel")
        self._use(packs)

    def _use(self, packs):
        """Read `packs`: the layers, admin and every index built on first use start afresh (what
        attaching a pack fetched on demand needs). A share-alike (`-sa`) pack is refused unless
        data.share_alike is set."""
        check_packs(packs, self.settings.data.share_alike)
        packs = _world_first(packs)
        self.packs = packs
        # the compiled engine (crates/placewise-engine) over the same packs, memory-mapped once;
        # it makes the Places too (Layers)
        self._engine = _core.Engine([p._core.pack for p in packs], naming_tables())
        # rules naming an id these packs retired apply to its successor (docs/overrides.md)
        redirected = getattr(self._overrides_given, "redirected", None)
        if callable(redirected):
            self.overrides = redirected([p._core.pack for p in packs])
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

    def suggest(self, text, limit=10, **context):
        """Type-ahead: `find(text, prefix=True)` with the same options."""
        return self.find(text, limit=limit, prefix=True, **context)

    def get(self, ident, **options):
        """The Entity with placewise id `ident` (placewise.search.get; `languages` as lookup)."""
        return self.search.get(ident, **options)

    def outline(self, ident, simplify_m=None):
        """The outline of the place with id `ident` as a GeoJSON geometry dict ((lon, lat) order,
        holes under their rings; simplify_m: within that many metres), or None for a place known
        only as a point; KeyError for an unknown id."""
        entity = self.get(ident, geometry=True)
        return entity.outline.to_geojson(simplify_m) if entity.outline is not None else None

    @once
    def _gazetteer(self):
        from placewise.search import SearchGazetteer

        return SearchGazetteer(self)

    def parse(self, texts, *, context=None):
        """Free-text locations ("Toronto, ON; Remote - US") read, cities confirmed by search -> one
        dict per text, in order (remote, work_modes, remote_scope, places, unparsed), as
        `Client.parse` answers. A single string gives a single dict. `context`: the country or
        countries the texts most likely refer to. placewise.text.parse_location gives the whole
        ParsedLocation."""
        from placewise.text.answer import parse_texts

        if isinstance(texts, str):
            return parse_texts([texts], self._gazetteer, context)[0]
        return parse_texts(texts, self._gazetteer, context)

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
        _ondemand.before_lookup(self, lats, lons, worldview, languages)
        return self._lookup(lats, lons, worldview, near, everything=True, altitude=altitude_m, prefs=prefs)

    def lookup_area(self, south=None, west=None, north=None, east=None, *, polygon=None, worldview=None,
                    near=True, languages=None):  # fmt: skip
        """The AreaResult for a box (WGS84 degrees, edges included; west > east crosses the
        antimeridian) or a `polygon` (GeoJSON, or [lon, lat] rings): each field as `lookup` has it
        at every point of the area, or empty and named in `straddles` (docs/area-lookup.md)."""
        area = box_or_polygon(south, west, north, east, polygon)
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
        lat, lon = (np.asarray(v, dtype=np.float64).ravel() for v in (lats, lons))
        alt = None if altitude is None else np.asarray(altitude, dtype=np.float64)
        if alt is not None:  # one for every point, or one each (a list of one is not one for all)
            alt = np.full(len(lat), float(alt)) if alt.ndim == 0 else alt.ravel()
            if len(alt) != len(lat):
                raise ValueError(f"{len(lat)} points but {len(alt)} altitudes")
        near = bool(near)
        # each distinct point once, in passes that bound the memory (crates/placewise, points.rs)
        lat, lon, alt, of, passes = _core.lookup_points(lat, lon, alt, near, everything)
        order, locked = self._order(worldview)
        results = []
        for start, stop in passes:
            part = slice(start, stop)
            results += self._run(lat[part], lon[part], None if alt is None else alt[part], order, locked,
                                 near, everything, prefs)  # fmt: skip
        return results if of is None else [results[i] for i in of]

    def _run(self, lat, lon, alt, order, locked, near, everything, prefs=None):
        """The Results of distinct, valid points, in one pass of the steps."""
        prefs = prefs if prefs is not None else self.names.prefs()
        parks = everything or self._rules_read_parks
        found = self._engine.results(
            lat, lon, alt, list(order), near, bool(everything), bool(parks), self._lookup_settings, prefs,
        )  # fmt: skip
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
        """(label, label_parts) recomposed from a Result's fields, for the override engine after a rename."""
        if result.water is not None:  # on water: the label names it, whatever else was renamed
            water = result.water.place
            text = _core.water_rephrase(result.label, water.name, list(water.aliases))
            if text is not None:
                return text, (LabelPart("water", water.name),)
        if result.country is None and result.admin1 is None:
            return (
                result.label,
                result.label_parts,
            )  # offshore labels name a reference place, not the result's fields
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


def _accepts(func, name):
    try:
        return name in inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False


def _plain_order(order):
    return (order,) if isinstance(order, str) else tuple(order)
