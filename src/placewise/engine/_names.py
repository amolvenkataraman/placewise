"""Names in local languages for the Places a Geocoder makes (#14, docs/naming.md).

The compiled engine resolves every name from the packs' names tables as it makes the Places; this
only carries the settings across.
"""

from placewise import _core


class Names:
    """The Geocoder's naming settings, as the engine takes them, per languages list."""

    def __init__(self, engine, settings):
        self.any = bool(engine.has_names())
        self._languages = tuple(settings.languages)
        self._regions = sorted((r, list(t)) for r, t in settings.regions.items())
        self._prefs = {}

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
