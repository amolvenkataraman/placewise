"""Names in local languages for the Places a Geocoder makes (#14, docs/naming.md).

The compiled engine resolves every name (placewise._core.Engine.place_names, from the packs'
names tables); this only carries the settings across and puts the answer on the Places: `name`
(the resolved name, or the maker's stored name when no display name answers), `name_en` and
`names`. Without names tables a Place is left exactly as its maker made it.
"""

import dataclasses
import threading

from placewise import _core
from placewise.model import Name


class Names:
    """The Geocoder's naming settings and the names of the rows it has named, per languages list."""

    def __init__(self, engine, settings):
        self._engine = engine
        self.any = bool(engine.has_names())
        self._languages = tuple(settings.languages)
        self._regions = sorted((r, list(t)) for r, t in settings.regions.items())
        self._prefs = {}
        self._rows = {}  # (languages, layer key) -> {row: answer or None}
        self._lock = threading.Lock()

    def prefs(self, languages=None):
        """The NamePrefs for a query's `languages` (a list, or comma-separated text; None: the
        setting's), canonical and cached."""
        if languages is None:
            key = self._languages
        else:
            listed = languages.split(",") if isinstance(languages, str) else languages
            key = tuple(_core.language_tag(str(t)) for t in listed if str(t).strip()) or ("local",)
        found = self._prefs.get(key)
        if found is None:
            found = self._prefs[key] = _core.NamePrefs(list(key), self._regions)
        return found

    def place(self, place, key, row, prefs):
        """`place` (a layer row's, as its maker made it) with its names resolved by `prefs`."""
        if not self.any or place is None:
            return place
        cache = self._rows.setdefault((tuple(prefs.languages), key), {})
        if row not in cache:
            found = self._engine.place_names(key, [row], prefs)
            with self._lock:
                cache[row] = None if found is None else found[0]
        answer = cache[row]
        if answer is None:
            return place
        name, name_en, names = answer
        return dataclasses.replace(
            place,
            name=name or place.name,
            name_en=name_en,
            names=tuple(Name(text, tag, kind, source or None) for text, tag, kind, source in names),
        )

    def fill(self, pairs, prefs):
        """Resolve many (layer key, row) at once, so place() then reads its cache."""
        if not self.any:
            return
        by_key = {}
        for key, row in pairs:
            by_key.setdefault(key, set()).add(row)
        for key, rows in by_key.items():
            cache = self._rows.setdefault((tuple(prefs.languages), key), {})
            todo = sorted(r for r in rows if r not in cache)
            if not todo:
                continue
            found = self._engine.place_names(key, todo, prefs)
            with self._lock:
                for i, r in enumerate(todo):
                    cache[r] = None if found is None else found[i]
