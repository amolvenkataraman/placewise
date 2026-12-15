"""Named points that sit inside a country pack's polygons: CGNDB's populated places inside census
subdivisions (Lake Louise inside Improvement District No. 9, Scarborough inside Toronto).

A point layer with `name`, `generic` (the kind of place: "Hamlet", "Urban Community") and `scale`
(the map scale from which the name is shown: a prominence). The compiled engine reads them
(crates/placewise-engine, naming/points.rs); this makes their Places.
"""

from placewise.model import Place, Point

from .._layers import codes, source_of


def point_maker(kind):
    """A Place maker for a point layer of named places."""

    def make(get, layer, i):
        return Place(
            get("id"), get("name") or get("id"), kind, point=Point(float(layer.lat[i]), float(layer.lon[i])),
            codes=codes(get, "generic", "province"), source=source_of(layer),
        )  # fmt: skip

    return make
