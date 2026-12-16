"""Entities from ranked candidates: the place (id, name, kind, codes, aliases), its point, box,
radius and (on request) outline, and where it is (city, region, country), looked up for all
results at once and cached.

Context comes from reverse lookup's country and admin1 rules (`context.Where`) on the default
worldview, and from the Geocoder's full reverse lookup when another worldview applies or a city
is wanted (neighbourhoods, postal codes, airports, landmarks). Either way it carries how each part
was found (Result.matches) and which of country and region are unsure: not inside the polygon, or
near another one's coarse border (`context.near_border`)."""

import threading
from collections import OrderedDict

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.constants import search as const
from placewise.constants._keys import city_key as name_key
from placewise.constants.names import PLACE_KINDS
from placewise.model import BBox, Entity, Outline, Place, Point, Relation

from .context import Where, near_border

__all__ = ["Contexts", "entity", "level", "light_place", "name_key", "place", "point_entity"]


def level(kind):
    return const.CONTEXT_LEVEL.get(kind, const.CONTEXT_LEVEL_DEFAULT)


class Contexts:
    """(city, region, country, admin1 code, matches, unsure) for points, per worldview, with an LRU
    cache: `matches` {"city" | "region" | "country": Match}, `unsure` the frozenset of "country"
    and "region" when not guaranteed."""

    def __init__(self, geocoder, size=const.REVERSE_CACHE_SIZE):
        self.geocoder = geocoder
        self.size = size
        self._cache = OrderedDict()
        self._lock = threading.Lock()

    def get(self, lat, lon, want_city, worldview, languages=None):
        order = self._order(worldview)
        langs = None if languages is None else tuple(languages)
        keys = [
            (round(a, 5), round(b, 5), c, order, langs) for a, b, c in zip(lat, lon, want_city, strict=True)
        ]
        out = [None] * len(keys)
        with self._lock:
            for i, k in enumerate(keys):
                if k in self._cache:
                    self._cache.move_to_end(k)
                    out[i] = self._cache[k]
        todo = [i for i, v in enumerate(out) if v is None]
        if todo:
            found = self._compute(
                [lat[i] for i in todo], [lon[i] for i in todo], [want_city[i] for i in todo], order, langs
            )
            with self._lock:
                for i, value in zip(todo, found, strict=True):
                    out[i] = value
                    self._cache[keys[i]] = value
                while len(self._cache) > self.size:
                    self._cache.popitem(last=False)
        return out

    def _order(self, worldview):
        order, locked = self.geocoder._order(worldview)
        return tuple(order) + (("locked",) if locked else ())

    def _compute(self, lat, lon, want_city, order, languages=None):
        lat, lon = np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64)
        out = [None] * len(lat)
        view = [o for o in order if o != "locked"]
        admin = self.geocoder.admin
        country_near, admin1_near = near_border(admin, lat, lon)
        full = [i for i, w in enumerate(want_city) if w or view != ["de_facto"]]
        if full:
            results = self.geocoder._lookup_places(
                lat[full], lon[full], worldview=view or None, languages=languages
            )
            for i, r in zip(full, results, strict=True):
                out[i] = self.of_result(r, (country_near[i], admin1_near[i]))
        rest = [i for i, v in enumerate(out) if v is None]
        if rest:
            where = Where(admin, lat[rest], lon[rest])
            for j, i in enumerate(rest):
                matches = where.matches(j)
                near = (country_near[i], admin1_near[i])
                out[i] = (None, where.admin1_name[j], where.country[j], where.admin1[j], matches,
                          _unsure(matches, near, world_admin1=True))  # fmt: skip
        return out

    def of_result(self, r, near=None):
        """The context of a reverse lookup Result; `near` (country, admin1) near_border flags for its
        point (None: measure them here)."""
        if near is None:
            flags = near_border(self.geocoder.admin, [r.lat], [r.lon])
            near = (flags[0][0], flags[1][0])
        city = r.city or r.locality
        admin1 = r.admin1.codes.get("iso", "").partition("-")[2] if r.admin1 else None
        found = {
            "city": r.matches.get("city" if r.city else "locality") if city else None,
            "region": r.matches.get("admin1") if r.admin1 else None,
            "country": r.matches.get("country") if r.cc else None,
        }
        matches = {f: m for f, m in found.items() if m is not None}
        # a country pack's admin1 (US counties' states, Indian states ...) has fine borders
        world = self.geocoder.admin.layers.source(lookup_const.ADMIN1, "")
        world_admin1 = r.sources.get("admin1", "").startswith(world)
        return (
            city.name if city else None,
            r.admin1.name if r.admin1 else None,
            r.cc,
            admin1 or None,
            matches,
            _unsure(matches, near, world_admin1),
        )


def _unsure(matches, near, world_admin1):
    """{"country", "region"} that aren't guaranteed: found other than inside the polygon, or near
    another outline (`near`: the (country, admin1) near_border flags); admin1 border flags only
    matter where the world pack's admin1 decided the region."""
    out = set()
    for field, close in (("country", near[0]), ("region", near[1] and world_admin1)):
        m = matches.get(field)
        if m is not None and (m.relation != Relation.WITHIN or close):
            out.add(field)
    return frozenset(out)


def place(index, pack, layer, row, kind, context, renames, outlines=False):
    """(Place, Resolved) for one feature; `context` (city, region, country, admin1 code)."""
    resolved = _resolve(index, layer, row, outlines)
    columns = resolved.columns
    codes = {c: str(columns[c]) for c in const.CODE_COLUMNS if columns.get(c) not in (None, "")}
    if context[2]:
        codes["iso2"] = context[2]
    if context[3]:
        codes["admin1"] = context[3]
    aliases = tuple(a for a in str(columns.get("aliases") or "").split("|") if a)
    rename = renames.get(resolved.id)
    name = rename.name if rename is not None else resolved.name
    if rename is not None:
        aliases = (*rename.aliases, resolved.name, *aliases)
    layer_obj = pack[resolved.layer]
    tier = columns.get("tier")
    built = Place(
        id=resolved.id,
        name=name,
        kind=kind,
        point=Point(resolved.lat, resolved.lon),
        bbox=resolved.bbox,
        tier=int(tier) if tier is not None else None,
        codes=codes,
        aliases=tuple(dict.fromkeys(aliases)),
        source=layer_obj.sources[0] if layer_obj.sources else None,
    )
    return built, resolved


def entity(built, resolved, context, score, alternates=(), geometry=False):
    lvl = level(built.kind.value)
    outline = None
    if geometry and resolved.outlines:
        outline = Outline(tuple(ring for o in resolved.outlines for ring in o.rings))
    return Entity(
        place=built,
        point=built.point,
        bbox=resolved.bbox,
        radius_km=max(float(resolved.radius_km), 0.0),
        outline=outline,
        score=round(float(score), 6),
        alternates=tuple(alternates),
        **_shown(context, lvl),
    )


def _shown(context, lvl):
    """The Entity's city, region, country and context_matches / context_certain for the parts its
    kind's level shows (a state carries its country, not a region of its own)."""
    shown = {
        "city": context[0] if lvl >= const.CONTEXT_LEVEL_DEFAULT else None,
        "region": context[1] if lvl >= 2 else None,
        "country": context[2] if lvl >= 0 else None,
    }
    matches, unsure = context[4], context[5]
    return {
        **shown,
        "context_matches": {f: m for f, m in matches.items() if shown.get(f) is not None},
        "context_certain": not any(shown.get(f) is not None for f in unsure),
    }


def light_place(index, pack, layer, row, kind, lat, lon):
    """A Place without a lookup, for alternates."""
    lyr = pack[index.layers[layer]]
    return Place(
        id=lyr.value("id", row) or f"{pack.name}/{lyr.name}:{row}",
        name=lyr.value("name", row) or "?",
        kind=PLACE_KINDS[kind],
        point=Point(lat, lon),
        source=lyr.sources[0] if lyr.sources else None,
    )


def point_entity(result, lat, lon, context):
    """The Entity for coordinates typed as text: the point, named by its reverse lookup; `context`
    that Result's (Contexts.of_result)."""
    label = result.label or f"{lat:.6f}, {lon:.6f}"
    built = Place(
        id=f"{const.GEO_SCHEME}:{lat:.6f},{lon:.6f}",
        name=label,
        kind="custom",
        point=Point(lat, lon),
        codes={"iso2": result.cc} if result.cc else {},
    )
    return Entity(
        place=built,
        point=built.point,
        bbox=BBox(lat, lon, lat, lon),
        radius_km=0.0,
        score=1.0,
        **_shown(context, const.CONTEXT_LEVEL_DEFAULT),
    )


def _resolve(index, layer, row, outlines):
    try:
        return index.resolve(layer, row, outlines=outlines)
    except TypeError:  # an index whose resolve always builds the outlines
        return index.resolve(layer, row)


def build(packs, contexts, renames, pool, scores, groups, worldview, geometry, names=None):
    """The Entities of the merged groups, best score first: each group's best candidate as the
    place, the others as its alternates, with where they are looked up for all at once. `names`:
    (the Geocoder's Names, NamePrefs) naming the places in local languages (#14); a renamed
    place keeps its override's name."""
    if not groups:
        return []
    reps = [g[0] for g in groups]
    kinds = [PLACE_KINDS[int(pool.kind[i])] for i in reps]
    want_city = [level(k) >= const.CONTEXT_LEVEL_DEFAULT for k in kinds]
    lats = [float(pool.lat[i]) for i in reps]
    lons = [float(pool.lon[i]) for i in reps]
    languages = None if names is None else tuple(names[1].languages)
    found = contexts.get(lats, lons, want_city, worldview, languages)

    def named(p, pack, layer, row):
        if names is None or p.id in renames:
            return p
        resolver, prefs = names
        return resolver.place(p, f"{pack.name}/{pack.names.layers[layer]}", row, prefs)

    out = []
    for group, kind, where in zip(groups, kinds, found, strict=True):
        i = group[0]
        pack = packs[int(pool.pack[i])]
        built, resolved = place(
            pack.names, pack, int(pool.layer[i]), int(pool.row[i]), kind, where, renames, geometry
        )
        built = named(built, pack, int(pool.layer[i]), int(pool.row[i]))
        alternates = []
        for j in group[1:]:
            other = packs[int(pool.pack[j])]
            alt = light_place(
                other.names,
                other,
                int(pool.layer[j]),
                int(pool.row[j]),
                int(pool.kind[j]),
                float(pool.lat[j]),
                float(pool.lon[j]),
            )
            alternates.append(named(alt, other, int(pool.layer[j]), int(pool.row[j])))
        score = max(float(scores[j]) for j in group)
        out.append(entity(built, resolved, where, score, alternates, geometry))
    out.sort(key=lambda e: -e.score)
    return out


def added(rule):
    """An Entity for a place an override rule adds (it has no pack row)."""
    built = Place(id=rule.id, name=rule.name, kind=rule.kind, point=rule.point)
    km = rule.radius_m / 1000
    from placewise.geo.shapes import bbox_around

    return Entity(
        place=built,
        point=rule.point,
        bbox=BBox(*bbox_around(rule.point.lat, rule.point.lon, km)),
        radius_km=km,
        score=1.0,
    )
