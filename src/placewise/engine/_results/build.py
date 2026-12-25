"""Results from the compiled engine's answer (crates/placewise-engine, results/): the engine gives,
per point, its fields as layer rows, its nearby entries, time zone, sources, label and matches;
this asks the engine for the Places (each once) and makes the Result objects.

`label_parts` has the names a label is made of, smallest first, and `label` their text: Chinese and
Japanese names largest first with nothing between them, any others smallest first with commas. It is
"<name>, <admin1>, <country>", consecutive repeats dropped ("New York, United States"),
where <name> is the locality (label.style "locality", the default) or the city (style "city"),
each falling back to the other; in a national or state park it is "<name>, <park>", or the park
alone without one (label.parks, on by default); label.template formats any field instead (only
`{field}` placeholders and `{{`, `}}`). Far offshore, the label names a reference place:
"Offshore, 15 km S of Toronto", and the time zone is the nautical zone of the longitude
(Etc/GMT+10 at 150 W; source "nautical:longitude"). On a sea or lake, the label names it ("On
Lake Ontario"; its name alone in another language). `compose` is the same rule for a Result's
fields, for the overrides' relabel.
"""

from placewise import _core
from placewise.model import LabelPart, Match, Nearby, Relation, Result

# the place fields, as crates/placewise-engine results/label.rs PLACE_FIELDS
FIELDS = ("country", "admin1", "admin2", "city", "locality", "sublocality", "borough", "postal", "admin3")
_RELATIONS = {r.value: r for r in Relation}
_WITHIN = Match(Relation.WITHIN, 0.0)  # shared: Matches are frozen


def build(geo, lat, lon, found, locked, prefs=None):
    """One Result per point from placewise._core.Engine.results' answer `found`; `prefs` names
    the Places (placewise._core.NamePrefs, None: the settings')."""
    spec, fields, regions, within, near, airport, water, tz, disputed, sources, labels, matches = found
    prefs = prefs if prefs is not None else geo.names.prefs()
    places = _places(geo, spec, prefs)
    view_prefs = prefs if geo.names.any else None  # a view's names in other languages need names tables
    places.append(None)  # index -1: no place
    admin, data_version = geo.admin, geo.data_version

    def nearby(entry):
        if entry is None:
            return None
        k, rel, km, bearing, word = entry
        return Nearby(places[k], _RELATIONS[rel], km, bearing, word)

    results = []
    for i, (la, lo) in enumerate(zip(lat.tolist(), lon.tolist(), strict=True)):
        f = fields[i]
        d = disputed[i]
        results.append(
            Result(
                lat=la, lon=lo, label=labels[i][0],
                label_parts=tuple(LabelPart(*p) for p in labels[i][1]),
                country=places[f[0]], admin1=places[f[1]],
                admin2=places[f[2]], city=places[f[3]], locality=places[f[4]], sublocality=places[f[5]],
                borough=places[f[6]], postal=places[f[7]], admin3=places[f[8]], tz=tz[i],
                regions=tuple(places[k] for k in regions[i]), within=tuple(places[k] for k in within[i]),
                near=tuple(nearby(e) for e in near[i]), airport=nearby(airport[i]), water=nearby(water[i]),
                disputed=None if d is None else admin.disputed(*d, locked, view_prefs), sources=sources[i],
                matches={
                    k: _WITHIN if rel == "within" and not drawn[0] else Match(_RELATIONS[rel], km, *drawn)
                    for k, rel, km, *drawn in matches[i]
                },
                data_version=data_version,
            )
        )  # fmt: skip
    return results


def _places(geo, spec, prefs):
    """The Place of each (layer key, row, make) the engine named, made by the engine's makers
    (crates/placewise-engine, results/makers.rs: the layer's own, or one a naming rule makes from
    it) and named in `prefs`' languages where the packs have names tables (a row's own name: made
    "", "sublocality" or "admin2"; a borough, a post office's area or a view's unit or name keeps
    the name its rule gives it)."""
    return geo.layers.places(spec, prefs if geo.names.any else None)


def _leading(get):
    """What tells which names the label has before the state's (results/label.rs, Leading::read): the
    sources of the smaller place, the town and the city, the city's id, and the first field of the
    label as it was, since a rename cites its rule as the source."""
    sources, city, parts = get("sources") or {}, get("city"), get("label_parts")
    return (
        tuple(sources.get(f) for f in ("sublocality", "locality", "city")),
        city.id if city else None,
        parts[0].field if parts else None,
    )


def compose(label_settings, fields):
    """(label, label_parts) from a Result's fields (a dict of them, or the Result itself), by the
    compiled engine's rule (crates/placewise-engine, results/label.rs)."""
    get = fields.get if isinstance(fields, dict) else lambda k: getattr(fields, k)
    matches = get("matches") or {}
    places = []
    for name in FIELDS:
        p, m = get(name), matches.get(name)
        places.append(
            None
            if p is None
            else (
                p.name,
                None if p.point is None else (p.point.lat, p.point.lon),
                None if m is None else m.distance_km,  # how far the point is from it
            )
        )
    regions, within = get("regions") or (), get("within") or ()
    parks = [
        (p.name, p.tier, p.codes.get("designation"), None if p.bbox is None else p.bbox.as_tuple())
        for p in within
    ]
    airport, water, country = get("airport"), get("water"), get("country")
    label, made_of = _core.compose_label(
        label_settings.style, label_settings.template, bool(label_settings.parks), places,
        regions[0].name if regions else None, parks, airport.place.name if airport else None,
        water.place.name if water else None, country.name_en if country else None,
        *_leading(get),
    )  # fmt: skip
    return label, tuple(LabelPart(*p) for p in made_of)
