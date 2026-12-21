"""The overrides engine: rules from the repo, the calling app and the user's own file, applied to answers.

Layers stack DATA < REPO < APP < LOCAL. `apply` runs the rules from the lowest layer to the highest
(file order within a layer), so a higher layer, or a later rule in the same layer, has the last
word. Tune rules are merged first (knob by knob, same precedence) and applied once at the end, so a
lower layer can't throw away entries that a higher layer's wider radius would keep.

Every field a rule changes is cited in `Result.sources[field]` as "override:<origin>", where origin
is "<layer>:<file>#<rule number>" ("repo:aliases.toml#1", "local:overrides.toml#3", "app#2"). Local
files are cited by file name only, so answers never carry the user's directory layout.

The rules run in the compiled core (crates/placewise-engine, `overrides`), the same engine the
wasm build applies; this wraps it: the rules as the model's dataclasses, GeoJSON areas read here
(the core reads no files), answers handed over as `Result.to_dict()`.
"""

import dataclasses

from placewise import _core
from placewise.model import OverrideSet, PlaceKind, Result
from placewise.model.overrides import RULE_TYPES, _geojson_features, _resolve

from .state import Entry, tag

_TYPE_NAMES = {rule_type: name for name, rule_type in RULE_TYPES.items()}


class OverrideEngine:
    """Rules from every layer, in the order they apply. Build one with `load_overrides`."""

    __slots__ = ("_core", "_entries", "_redirects")

    def __init__(self, sets=()):
        """`sets`: OverrideSets, or (OverrideSet, base_dir) pairs for rules read from a file."""
        entries = []
        for item in sets:
            override_set, base_dir = item if isinstance(item, tuple) else (item, None)
            entries.extend(Entry(rule, override_set.layer, base_dir) for rule in override_set.rules)
        entries.sort(key=lambda e: e.layer.precedence)  # stable: file and rule order survive
        self._entries = tuple(entries)
        self._redirects = ()  # per entry, the retired ids it named (redirected)
        self._core = None  # built on first use (it reads GeoJSON areas)

    def redirected(self, packs):
        """These rules with every id a release retired replaced by its successor, by the tables of
        retired ids `packs` (placewise._core.Pack) carry (docs/overrides.md, "Retired ids"), through
        the core's resolver, as `get` follows them; this engine itself when no rule names one.
        `explain` lists what each rule had redirected."""
        entries, redirects = [], []
        for e in self._entries:
            rule, found = _core.override_redirected(_TYPE_NAMES[type(e.rule)], e.rule.to_dict(), packs)
            if found:
                e = dataclasses.replace(e, rule=type(e.rule).from_dict({**rule, "origin": e.rule.origin}))
            entries.append(e)
            redirects.append(tuple(found))
        if not any(redirects):
            return self
        out = OverrideEngine()
        out._entries, out._redirects = tuple(entries), tuple(redirects)
        return out

    @classmethod
    def from_documents(cls, documents):
        """From (layer, document, origin) or (layer, document, origin, base_dir) tuples."""
        sets = []
        for layer, doc, origin, *rest in documents:
            sets.append((OverrideSet.from_dict(layer, doc, origin), rest[0] if rest else None))
        return cls(sets)

    @property
    def rules(self):
        return tuple(e.rule for e in self._entries)

    def __len__(self):
        return len(self._entries)

    def __repr__(self):
        counts = {}
        for e in self._entries:
            counts[e.layer.value] = counts.get(e.layer.value, 0) + 1
        return f"OverrideEngine({counts})"

    def _compiled(self):
        if self._core is None:
            rows, shapes = [], {}
            for e in self._entries:
                base = None if e.base_dir is None else str(e.base_dir)
                rows.append((e.layer.value, _TYPE_NAMES[type(e.rule)], e.rule.to_dict(), e.rule.origin, base))
                for path in _geojson_paths(e.rule):
                    shapes[(base, path)] = _read_shapes(path, e.base_dir)
            self._core = _core.Overrides(rows, shapes)
        return self._core

    # --- reverse lookups ------------------------------------------------------------------------

    def apply(self, result, lat, lon, relabel=None):
        """A new Result with every rule applied. `relabel(result)`, if given, recomposes
        (label, label_parts) after a rule renamed something it shows (unless a label rule set the
        label text)."""
        return self._apply(result, lat, lon, relabel, every=False)

    def _apply(self, result, lat, lon, relabel, every):
        core = self._compiled()
        if not core.changes_answers():
            return dataclasses.replace(result)
        answer = result.to_dict()
        try:
            found, names_changed, label_set = core.apply(answer, lat, lon, every)
        except _core.OverrideAreaError as e:
            path, base_dir, _ = e.args
            # read it again: raises where the file still can't be read, as before
            core.set_shapes(base_dir, path, _outlines(_geojson_features(_resolve(path, base_dir))))
            found, names_changed, label_set = core.apply(answer, lat, lon, every)
        out = Result.from_dict(found)
        if relabel is not None and names_changed is not None and not label_set:
            label, parts = relabel(out)
            if label != out.label:
                sources = {**out.sources, "label": tag(names_changed)}
                out = dataclasses.replace(out, label=label, label_parts=parts, sources=sources)
        return out

    def apply_area(self, result, area, straddles, distances, relabel=None):
        """An area lookup's answer with every rule applied over the area (docs/area-lookup.md,
        "Override rules"): (Result, straddles, distances). `area` is a
        placewise._core.Area; a rule whose area crosses it makes only the fields it writes straddle."""
        core = self._compiled()
        if not core.changes_answers():
            return dataclasses.replace(result), tuple(straddles), dict(distances)
        answer = result.to_dict()
        args = (answer, area, list(straddles), dict(distances))
        try:
            found, names_changed, label_set, straddles, distances = core.apply_area(*args)
        except _core.OverrideAreaError as e:
            path, base_dir, _ = e.args
            core.set_shapes(base_dir, path, _outlines(_geojson_features(_resolve(path, base_dir))))
            found, names_changed, label_set, straddles, distances = core.apply_area(*args)
        out = Result.from_dict(found)
        if relabel is not None and names_changed is not None and not label_set:
            label, parts = relabel(out)
            if label != out.label:
                sources = {**out.sources, "label": tag(names_changed)}
                out = dataclasses.replace(out, label=label, label_parts=parts, sources=sources)
        return out, tuple(straddles), dict(distances)

    def tuning(self, place=None, *, id=None, kind=None):
        """Merged Tune knobs ({"tier", "near_km", "fame", "boost"}, only those set) for a place, or for
        rules targeting exactly an id or a kind. Higher layers and later rules win knob by knob."""
        if place is not None:
            return self._compiled().place_tuning(place.to_dict())
        kind = PlaceKind(kind).value if kind is not None else None
        return self._compiled().tuning(id, kind)

    # --- forward search -------------------------------------------------------------------------

    def resolve_name(self, text, country=None, near=None):
        """Entity ids a name means by override, highest precedence first: alias rules, plus the
        names and aliases given by rename, region and add rules. `country` (ISO alpha-2) and
        `near` ((lat, lon)) skip aliases restricted to somewhere else. Ids hidden or removed by a
        rule are left out."""
        if near is not None:
            near = (float(near.lat), float(near.lon)) if hasattr(near, "lat") else tuple(map(float, near))
        return self._compiled().resolve_name(str(text), country, near)

    def explain(self):
        """Every rule, in the order it applies: [{"layer", "type", "origin", "rule"}], and
        "redirected" ([{"from", "to", "note"}], `to` None for an id with no successor) for a rule
        that named an id a release retired."""
        out = self._compiled().explain()
        for said, found in zip(out, self._redirects, strict=False):
            if found:
                said["redirected"] = [{"from": f, "to": t, "note": n} for f, t, n in found]
        return out


def _geojson_paths(rule):
    areas = [getattr(rule, "within", None)]
    out = [a.geojson for a in areas if a is not None and getattr(a, "geojson", None) is not None]
    polygon = getattr(rule, "polygon", None)
    return [*out, polygon] if polygon is not None else out


def _outlines(features):
    return [[list(ring) for ring in o.rings] for f in features for o in f.outlines]


def _read_shapes(path, base_dir):
    """A GeoJSON area's outlines, or why they can't be read (the rule fails where it reads them)."""
    try:
        return _outlines(_geojson_features(_resolve(path, base_dir)))
    except Exception as e:  # the rule keeps running, and raises when it gets there, as before
        return f"{type(e).__name__}: {e}"
