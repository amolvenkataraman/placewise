"""The layers a Geocoder reads and the Places made from their rows.

A layer is known by its key, "<pack>/<layer>" ("world/cities", "usa/places"), which is also how
Result.sources names it ("usa/places:polygon"). The world layers have fixed roles (countries,
admin1, cities, airports: the first pack that has each). The Places are made by the compiled
engine (crates/placewise-engine, results/makers.rs: each layer's maker, as every client has it);
this turns its answer into `placewise.model.Place` objects, each made once.
"""

from placewise.constants import lookup as const
from placewise.model import BBox, Name, Place, PlaceKind, Point

WORLD_ROLES = (const.COUNTRIES, const.ADMIN1, const.CITIES, const.AIRPORTS)


class Layers:
    def __init__(self, packs, engine=None):
        """`engine`: the compiled engine over the same packs that makes the Places (default: one
        made on first use)."""
        self.packs = packs
        self._engine = engine
        self._by_key = {}
        self._world = {}
        for role in WORLD_ROLES:
            pack = next((p for p in packs if role in p), None)
            if pack is not None:
                self._world[role] = self.add(pack, role)
        self._places = {}  # languages (None: stored names) -> {(key, row, make): Place}
        self._columns = {}

    # -- layers -------------------------------------------------------------------------------------

    def add(self, pack, name, maker=None):
        """Register pack[name]; returns its key. `maker` is ignored: the engine makes the Places
        (kept for callers written before)."""
        key = f"{pack.name}/{name}"
        self._by_key[key] = pack[name]
        return key

    @property
    def engine(self):
        if self._engine is None:
            from placewise import _core

            self._engine = _core.Engine([p._core.pack for p in self.packs])
        return self._engine

    def world(self, role):
        """The key of a world role's layer, or None when no pack has it."""
        return self._world.get(role)

    def has(self, role):
        return role in self._world

    def layer(self, key_or_role):
        """A layer by key, or a world layer by role; None when absent."""
        key = self._world.get(key_or_role, key_or_role)
        return self._by_key.get(key)

    def source(self, key_or_role, rule):
        key = self._world.get(key_or_role, key_or_role)
        return f"{key}:{rule}"

    def column(self, key_or_role, field):
        """A string column as a plain list (cached), or None when the layer lacks the field."""
        key = self._world.get(key_or_role, key_or_role)
        cache_key = (key, field)
        if cache_key not in self._columns:
            layer = self._by_key[key]
            self._columns[cache_key] = layer.column(field).tolist() if field in layer.fields else None
        return self._columns[cache_key]

    def value(self, key_or_role, field, row):
        """column(key_or_role, field)[row] ("" when the layer lacks the field), reading only that
        row unless the whole column is read already: a few Places needn't decode every name."""
        key = self._world.get(key_or_role, key_or_role)
        values = self._columns.get((key, field))
        if values is not None:
            return values[row]
        layer = self._by_key[key]
        if field not in layer.fields:
            return ""
        if layer.fields[field] == "str":
            return layer.value(field, row) or ""  # string 0 is the empty string, as column() has it
        return layer.column(field)[row].item()

    # -- places -------------------------------------------------------------------------------------

    def country_names(self):
        """The name of each countries row's Place (the ISO short names), [] without the layer:
        what the compiled engine's labels call the countries."""
        return list(self.engine.country_names())

    def place(self, key_or_role, row, make=""):
        """The Place of a layer row, as the engine's maker makes it (`make`: how a naming rule
        makes it, crates/placewise-engine naming::Make), with its stored name."""
        key = self._world.get(key_or_role, key_or_role)
        return self.places([(key, int(row), make, None)])[0]

    def places(self, spec, prefs=None):
        """The Places of (layer key, row, make, at) specs, each made once; named with `prefs`
        (a NamePrefs, resolved from the packs' names tables) or None (the stored names), in the
        languages of `at` first, the (layer key, row) of the point's admin 1 or country whose
        region's languages name every Place of a lookup (None: the row's own)."""
        cache = self._places.setdefault(None if prefs is None else tuple(prefs.languages), {})
        todo = [s for s in dict.fromkeys(spec) if s not in cache]
        if todo:
            for s, made in zip(todo, self.engine.places(todo, prefs), strict=True):
                cache[s] = _place(made)
        return [cache[s] for s in spec]


def _place(t):
    """A Place from the engine's tuple (placewise._core.Engine.places)."""
    pid, name, kind, point, bbox, tier, codes, aliases, source, type_, name_en, names = t
    return Place(
        pid, name, PlaceKind(kind), point=Point(*point) if point is not None else None,
        bbox=BBox(*bbox) if bbox is not None else None, tier=tier, codes=codes, aliases=aliases,
        source=source, type=type_, name_en=name_en, names=tuple(Name(*n) for n in names),
    )  # fmt: skip
