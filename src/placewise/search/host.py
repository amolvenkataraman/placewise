"""What the compiled search (placewise._core.Search, crates/placewise-search) asks of Python: what a
text names (placewise.text's reference tables), where points are (reverse lookup's country and
admin1 rules) and the override rules. Methods take and return plain values; their exceptions
come back out of the search call unchanged."""

from placewise.geo import coords
from placewise.text import metros
from placewise.text.parse import readings


class TextHost:
    """The text side alone: enough to read a query (placewise.search.parse_query)."""

    def readings(self, text):
        """(country alpha-2, admin1 code or None) readings of a country or region, likeliest first."""
        return [(cc, a1) for cc, a1 in readings(text)]

    def city_alias(self, name):
        """(city, country alpha-2, admin1 code or None) of the city `name` is another name of."""
        alias = metros.city_alias(name)
        return None if alias is None else (alias.city, alias.country, alias.admin1)

    def region_id(self, name):
        """The id of the curated region `name` means, or None."""
        metro = metros.find(name)
        return metro.id if metro is not None and metro.id else None

    def coordinates(self, text):
        """(lat, lon) for coordinates or a map URL, else None."""
        try:
            return coords.parse(text)
        except ValueError:
            return None


TEXT = TextHost()


class Host(TextHost):
    """The whole host for a Search: its Geocoder's admin layers and its override rules."""

    def __init__(self, admin, overrides):
        self._admin = admin
        self._resolve = getattr(overrides, "resolve_name", None)

    def locate(self, lat, lon):
        """[(country alpha-2 or None, admin1 code or None)] for each point, de facto."""
        from .context import Where

        where = Where(self._admin, lat, lon)
        return [(_text(c), _text(a)) for c, a in where.pairs()]

    def override_ids(self, raw, country, near):
        if self._resolve is None:
            return []
        return [str(i) for i in self._resolve(raw, country=country, near=near)]

    def generic_park(self, name):
        from placewise.engine._nearby.parks import generic_name

        return bool(generic_name(name or ""))


def _text(value):
    return None if value is None or value == "" else str(value)
