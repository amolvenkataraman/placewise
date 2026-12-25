"""The unit no drawn border crosses: the country as the world pack answers it, and an official layer of
states, governorates or districts where a pack has one.

`Higher(lat, lon)` gives each point's unit, a number from 0, or -1 outside the country. Without an
official layer the whole country is unit 0 (Natural Earth's own states are 1:10m, up to a few km off, so
they are not used). Ground the country's official layer leaves out is a unit of its own.

Contested ground (the world pack's `worldviews` areas) is outside unless the official layer has it: a row
drawn there would name one country's town where the answer depends on whom you ask.
"""

import numpy as np

from ...towns import country_codes

CONTESTED = ("Disputed", "Indeterminate", "Breakaway")


class Higher:
    def __init__(self, world, country, layer=None, column=None):
        """`layer`: a polygon layer of an opened pack; `column`: the units' own code, where several rows
        are one unit (the India pack's states and their `#india-view` rows)."""
        self.country, self._code = country, country_codes(world)
        self.layer, self.names = layer, [country]
        self.sources = tuple(layer.sources) if layer is not None else ()  # credited by what is clipped to it
        self._views = world["worldviews"]
        kinds = self._views.column("type").tolist()
        self._contested = np.array([k in CONTESTED for k in kinds] + [False])  # the last: in no area
        if layer is not None:
            keep = np.ones(len(layer.column("id")), dtype=bool)
            if "country" in layer.fields:
                keep = np.asarray(layer.column("country").tolist()) == country
            if "india_view_only" in layer.fields:  # de facto another country's ground
                keep &= ~np.asarray(layer.column("india_view_only"), dtype=bool)
            values = np.asarray(layer.column(column or "id").tolist(), dtype=object)
            names = sorted(set(values[keep].tolist()))
            at = {n: i + 1 for i, n in enumerate(names)}
            self.names = [country, *names]
            self._unit = np.array([at[v] if k else 0 for v, k in zip(values, keep, strict=True)] + [0])

    def __call__(self, lat, lon):
        lat, lon = np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64)
        out = np.where(self._code(lon, lat) == self.country, 0, -1).astype(np.int64)
        here = np.flatnonzero(out == 0)
        contested = self._contested[np.asarray(self._views.query(lat[here], lon[here]), dtype=np.int64)]
        if self.layer is not None:
            out[here] = self._unit[np.asarray(self.layer.query(lat[here], lon[here]), dtype=np.int64)]
        out[here[contested & (out[here] == 0)]] = -1
        return out


def open_higher(world, country, spec):
    """The Higher of `spec`: None, or "path/to/pack.pw:layer[:column]"."""
    if not spec:
        return Higher(world, country)
    from placewise.packs import open_pack

    path, _, rest = spec.partition(".pw:")
    layer, _, column = rest.partition(":")
    if not layer:
        raise ValueError(f"--higher {spec!r}: give PACK.pw:layer or PACK.pw:layer:column")
    return Higher(world, country, open_pack(path + ".pw")[layer], column or None)
