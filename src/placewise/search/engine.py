"""The search engine: a query in, ranked Entities out (docs/search.md).

The compiled search (placewise._core.Search, crates/placewise-search) reads the query, gathers
candidates from every pack's name index, ranks them under the text's and the caller's context and
merges one place found in several packs; it asks this package's Host what a text names and where
points are. Here the caller's context arguments are checked and normalised (context), and the
ranked groups become Entities with their city, region and country (entities), all at once.
"""

import dataclasses

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.model import Add, BBox, Entity, Hide, Point, RegionRule, Rename

from . import context as ctx_mod
from . import entities
from .host import Host


class Search:
    """Forward search over a Geocoder's packs, with its overrides (alias, rename, hide rules)."""

    def __init__(self, geocoder, overrides=None):
        self.geocoder = geocoder
        self.overrides = overrides if overrides is not None else geocoder.overrides
        self.packs = geocoder.packs
        rules = tuple(getattr(self.overrides, "rules", ()) or ())
        self.hidden = frozenset(
            r.id for r in rules if isinstance(r, Hide) or (isinstance(r, RegionRule) and r.remove)
        )
        self.renames = {r.id: r for r in rules if isinstance(r, Rename)}
        self.added = {r.id: r for r in rules if isinstance(r, Add) and r.id}
        self._core = None
        self._host = None
        self._built = None

    @property
    def core(self):
        """The compiled search over these packs (built on first use)."""
        if self._core is None:
            from placewise import _core

            self._core = _core.Search([p._core.pack for p in self.packs], set(self.hidden), self._cities())
        return self._core

    @property
    def built(self):
        """The core's Entity builder over these packs and the Geocoder's engine, with the
        override rules' renames and its cache of points' contexts (built on first use)."""
        if self._built is None:
            from placewise import _core

            renames = [(i, r.name, list(r.aliases)) for i, r in self.renames.items()]
            self._built = _core.Entities(self.core, self.geocoder._engine, renames)
        return self._built

    @property
    def host(self):
        if self._host is None:
            self._host = Host(self.geocoder.admin, self.overrides)
        return self._host

    def _cities(self):
        """(pack position, layer) of the world cities layer airport codes' served cities come from."""
        key = self.geocoder.layers.world(lookup_const.CITIES)
        if not key:
            return None
        name, _, layer = key.partition("/")
        for pos, pack in enumerate(self.packs):
            if pack.name == name and layer in pack:
                return pos, layer
        return None

    # -- public -------------------------------------------------------------------------------------

    def find(self, text, *, limit=10, prefix=False, worldview=None, geometry=False, languages=None,
             **context):  # fmt: skip
        """Ranked Entities for `text`; see placewise.search.find for the arguments."""
        if limit < 1:
            return []
        raw = " ".join(str(text).split())
        if not raw:
            raise ValueError("empty query: give a place name, code, id or coordinates")
        ctx = self.context(**context)
        # the effective languages: the query's, else the setting's (names in others rank lower)
        wanted = list(self.geocoder.names.prefs(languages).languages)
        found = self.core.find(raw, self.host, limit, prefix, *_args(ctx), languages=wanted)
        if isinstance(found, tuple):
            return [self._point(found, worldview, languages)]
        out = self._entities(found, worldview, geometry, languages)
        added = [entities.added(self.added[i]) for i in self._override_ids(raw, ctx) if i in self.added]
        return (added + out)[:limit] if added else out

    def get(self, ident, *, worldview=None, geometry=False, languages=None):
        """The Entity with placewise id `ident`; KeyError when no pack (or add rule) has it. An id
        a release retired answers its successor, `redirected_from` the id asked for
        (docs/pack-format.md, "Retired ids"); KeyError, saying why, for one with no successor."""
        ident, found, redirect = self.core.get(str(ident).strip(), self.host)
        if isinstance(found, tuple):
            return self._point(found, worldview, languages)
        if not found["groups"]:
            if ident in self.added and ident not in self.hidden:
                entity = entities.added(self.added[ident])
            elif redirect is not None and redirect[1] is None:
                old, _, note = redirect
                raise KeyError(f"{old!r} was retired with no successor: {note}")
            else:
                raise KeyError(f"no place with id {ident!r} in the open packs")
        else:
            entity = self._entities(found, worldview, geometry, languages)[0]
        return entity if redirect is None else dataclasses.replace(entity, redirected_from=redirect[0])

    def context(self, *, country=None, admin1=None, near=None, radius_km=None, bbox=None,
                within=None, kinds=None, strict=True):  # fmt: skip
        """The caller's context arguments, checked and normalised (context.Context)."""
        countries = ctx_mod.countries_of(country)
        admin = ctx_mod.admin1_of(admin1, countries)
        if radius_km is not None and (near is None or radius_km < 0):
            raise ValueError("radius_km needs near=(lat, lon) and can't be negative")
        return ctx_mod.Context(
            countries=countries,
            admin1=admin,
            near=_point(near) if near is not None else None,
            radius_km=float(radius_km) if radius_km is not None else None,
            bbox=_bbox(bbox) if bbox is not None else None,
            within=self._within(within) if within is not None else None,
            kinds=ctx_mod.kinds_of(kinds),
            strict=bool(strict),
        )

    # -- the steps ------------------------------------------------------------------------------------

    def _entities(self, found, worldview, geometry, languages=None):
        prefs = self.geocoder.names.prefs(languages)
        langs = list(prefs.languages)
        geo = self.geocoder
        rules, hook = entities.compiled_rules(geo.overrides)
        text = self.built.build(
            found, self._order(worldview), langs, prefs, bool(geometry), geo._lookup_settings,
            overrides=rules, lookup=entities.lookups(geo, langs) if hook else None,
        )  # fmt: skip
        return entities.entities(text)

    def _order(self, worldview):
        """The worldview order the contexts are looked up under, "locked" after it when an
        operator locked it (the cache keeps the two apart)."""
        order, locked = self.geocoder._order(worldview)
        return [*order, "locked"] if locked else list(order)

    def _point(self, point, worldview, languages=None):
        lat, lon = point
        result = self.geocoder.lookup(lat, lon, worldview=worldview, near=False, languages=languages)
        return entities.entities("[" + self.built.point(lat, lon, entities.seen(result)) + "]")[0]

    def _override_ids(self, raw, ctx):
        country = next(iter(ctx.countries)) if len(ctx.countries) == 1 else None
        return self.host.override_ids(raw, country, ctx.near)

    def _within(self, within):
        """The place a within= argument names (a place id, a name such as "GTA", or an Entity)."""
        if isinstance(within, Entity):
            within = within.place.id
        return _Within(self, self.core.within(str(within), self.host))


class _Within:
    """A compiled `within=` place, callable as the test (lat, lon arrays) -> inside."""

    def __init__(self, search, place):
        self._search, self.place = search, place

    def __call__(self, lat, lon):
        lat = np.atleast_1d(np.asarray(lat, dtype=np.float64))
        lon = np.atleast_1d(np.asarray(lon, dtype=np.float64))
        return self._search.core.inside(self.place, lat, lon, self._search.host)


def _args(ctx):
    """Context's fields as the compiled search takes them."""
    return (
        sorted(ctx.countries),
        list(ctx.admin1),
        ctx.near,
        ctx.radius_km,
        ctx.bbox,
        ctx.within.place if ctx.within is not None else None,
        sorted(ctx.kinds) if ctx.kinds is not None else None,
        ctx.strict,
    )


def _point(near):
    if hasattr(near, "lat"):
        return float(near.lat), float(near.lon)
    lat, lon = near
    Point(lat, lon)  # validates
    return float(lat), float(lon)


def _bbox(box):
    if isinstance(box, BBox):
        return box.as_tuple()
    return BBox(*box).as_tuple()
