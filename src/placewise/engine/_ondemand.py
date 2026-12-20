"""Packs on demand for a Geocoder that opened its packs from the store: before a batch lookup or a
search, work out the countries involved (from the world pack's country polygons) and the kinds of
place asked for, let the store fetch what auto mode allows (placewise.store.operations.ondemand), and attach
the new packs. Manual and locked modes never download; the store hints once instead.

What to fetch is the store's choice: by kind, country and language over an index-v3.json, whose packs
are split by region (jpn-postal, western-europe), among OPTIONAL_PACKS over an index.json.

A batch is checked once, before any point is looked up, and only while the store still has a
pack worth fetching (Store.pending), so a lookup with everything installed costs nothing extra.
"""

import numpy as np

from placewise import _core
from placewise.constants import lookup as const
from placewise.constants.names import PLACE_KINDS
from placewise.constants.store import COVERS_WORLD, KIND_NAMES, SEARCH_KIND_PACKS
from placewise.store.paths import parse_pack_path
from placewise.store.resolve.share_alike import is_share_alike, pack_is_share_alike

from ._index import best_per_query

OPTIONAL_PACKS = const.OPTIONAL_PACKS
_USABLE = frozenset(OPTIONAL_PACKS)
_CONTEXT = ("country", "admin1", "near", "kinds")
_KM_PER_DEGREE = 111.0  # of latitude; longitude degrees are never longer, so the margin is generous
_BOX_POINTS = 4096  # points tested against every bounding box at a time


def before_lookup(geocoder, lats, lons, worldview, languages=None):
    """Fetch and attach the packs a batch of points needs, if the store has any left to fetch."""
    store = geocoder._store
    if store is None:
        return
    reads = _reads(geocoder, languages)
    pending = store.pending(**reads)
    if not pending:
        return
    try:
        only = None if COVERS_WORLD in pending else pending
        countries = point_countries(geocoder, lats, lons, worldview, only=only)
    except ValueError:
        return  # a bad worldview: the lookup itself reports it
    if countries and (only is None or not only.isdisjoint(countries)):
        attach(geocoder, store.fetch_for(countries=countries, **reads))


def _reads(geocoder, languages=None):
    """What this Geocoder can use, as the store plans by: the packs it knows by name, the
    languages of a query (None: the settings') and the data release it has open."""
    names = geocoder.names
    return {
        "usable": _USABLE,
        "languages": names.languages(languages),
        "region_languages": names.regions,
        "release": geocoder.packs[0].version,
    }


def before_search(geocoder, text, options):
    """Fetch and attach the packs a search needs: those of its country, admin1, near point or text
    context ("Paris, TX"), and of the kinds it asks for (kinds="park": the park packs there)."""
    store = geocoder._store
    if store is None:
        return
    try:
        reads = _reads(geocoder, options.get("languages"))
        ctx = geocoder.search.context(**{k: options[k] for k in _CONTEXT if k in options})
    except ValueError:
        return  # the search itself reports the bad argument
    from placewise.search.query import parse_query

    countries = set(ctx.countries) | {cc for cc, _ in ctx.admin1 if cc}
    countries |= {cc for cc, _ in parse_query(text).context if cc}
    if ctx.near is not None:
        try:
            countries |= point_countries(geocoder, [ctx.near[0]], [ctx.near[1]], options.get("worldview"))
        except ValueError:
            return
    kinds = {
        SEARCH_KIND_PACKS[PLACE_KINDS[i]] for i in ctx.kinds or () if PLACE_KINDS[i] in SEARCH_KIND_PACKS
    }
    if countries or kinds or options.get("languages"):  # languages alone: the world's names packs
        attach(geocoder, store.fetch_for(countries=countries, extra_kinds=kinds, **reads))


def point_countries(geocoder, lats, lons, worldview=None, only=None):
    """The alpha-2 codes of the countries the valid points are in or just off (12 nmi); with a
    worldview other than de facto, every claimant of the area too, since that view may answer one;
    and a territory's own code beside its country's (GF, FR), since its postcodes are under that.
    `only` (alpha-2 codes) skips points outside those countries' bounding boxes first, which is
    most of the cost saved when the packs still missing cover a few countries. Invalid points are
    skipped here: the lookup itself reports them."""
    countries = geocoder.layers.layer(const.COUNTRIES)
    views = geocoder.admin.worldviews
    if countries is None or views is None:
        return set()
    lat = np.asarray(lats, dtype=np.float64).ravel()
    lon = np.asarray(lons, dtype=np.float64).ravel()
    lon = np.where(lon == 180, -180.0, lon)  # one meridian, as the engine reads it
    if lat.shape != lon.shape:
        return set()
    ok = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) <= 90) & (np.abs(lon) <= 180)
    de_facto = tuple(geocoder._order(worldview)[0]) == (const.DE_FACTO,)
    if only is not None and de_facto:
        only = {*only, *(country for country, _, code in _core.POSTAL_TERRITORIES if code in only)}
        ok &= _in_boxes(countries, views, only, lat, lon)
    lat, lon = lat[ok], lon[ok]
    if not len(lat):
        return set()
    cidx = _in_or_off(countries, lat, lon)
    rows = np.unique(cidx[cidx >= 0]).tolist()
    found = {views.code[r] for r in rows}
    if not de_facto:
        found |= {views.code[c] for r in rows for c in views.claimant_rows[r]}
    found |= _territories(geocoder, found, lat, lon)
    return {code for code in found if len(code) == 2}


def _in_or_off(layer, lat, lon):
    """The row of the layer each point is in or just off (12 nmi), -1 for none."""
    rows = np.atleast_1d(layer.query(lat, lon)).astype(np.int64)
    miss = np.flatnonzero(rows < 0)
    if len(miss):
        q, f, d = layer.near_boundary(lat[miss], lon[miss], const.TERRITORIAL_KM)
        best = best_per_query(q, d, len(miss))
        rows[miss[best >= 0]] = f[best[best >= 0]]
    return rows


def _territories(geocoder, countries, lat, lon):
    """The codes of the territories with postcodes of their own the points are in or just off."""
    codes = {unit: code for country, unit, code in _core.POSTAL_TERRITORIES if country in countries}
    admin1 = geocoder.layers.layer(const.ADMIN1) if codes else None
    if admin1 is None:
        return set()
    rows = np.unique(_in_or_off(admin1, lat, lon))
    ids = admin1.column("id")
    return {codes[unit] for r in rows.tolist() if r >= 0 and (unit := str(ids[r])) in codes}


def _in_boxes(countries, views, codes, lat, lon):
    """Points within the bounding box (widened by the 12 nmi offshore reach) of a countries row
    whose code is in `codes`; a box crossing the antimeridian has west > east."""
    rows = [r for r, code in enumerate(views.code) if code in codes]
    inside = np.zeros(len(lat), dtype=bool)
    if not rows:
        return inside
    margin = const.TERRITORIAL_KM / _KM_PER_DEGREE
    south, west, north, east = np.asarray(countries.bboxes())[rows].T[:, :, None]
    south, west, north, east = south - margin, west - margin, north + margin, east + margin
    wraps = west > east
    for start in range(0, len(lat), _BOX_POINTS):  # every box at once, a bounded number of points
        part = slice(start, start + _BOX_POINTS)
        y, x = lat[part], lon[part]
        after, before = x >= west, x <= east
        lon_ok = (after & before) | (wraps & (after | before))
        inside[part] = (lon_ok & (y >= south) & (y <= north)).any(axis=0)
    return inside


def attach(geocoder, paths):
    """Open the newly installed packs and rebuild the Geocoder around them (once per pack); one
    open at an older version makes way for the new."""
    if not paths:
        return
    from placewise.packs import open_pack

    with geocoder._attach_lock:
        have = {(p.name, p.version) for p in geocoder.packs}
        new = [pack for pack in map(open_pack, paths) if (pack.name, pack.version) not in have]
        if not new:
            return
        names = {p.name for p in new}
        world, rest = geocoder.packs[:1], [p for p in geocoder.packs[1:] if p.name not in names]
        geocoder._use([*world, *sorted([*rest, *new], key=_place)])


def _place(pack):
    """The order a Geocoder has its packs in, as `installed_packs` gives them: those known by name,
    share-alike packs, regional packs, names packs."""
    if pack.name in _USABLE:
        return 0, OPTIONAL_PACKS.index(pack.name), ""
    if pack_is_share_alike(pack):
        return 1, 0, pack.name
    return 2, pack.manifest.get("kind") == KIND_NAMES, pack.name


def installed_packs(store, share_alike=False, world=None):
    """The packs installed in the store to open beside `world` (its path), in order: those known
    by name (OPTIONAL_PACKS: country packs, world-wide and park packs), with `share_alike`
    (data.share_alike) the share-alike packs, then the regional and names packs of the world pack's
    release (Store.regional). Stores without `installed()` have none."""
    installed = getattr(store, "installed", None)
    if installed is None:
        return []
    names, found = installed(), []
    shared = sorted(n for n in names if share_alike and is_share_alike(n))
    for name in [*OPTIONAL_PACKS, *shared]:
        if name in names:
            try:
                found.append(store.current(name))
            except LookupError:  # not at the pinned version: the lookup goes on without it
                continue
    release = parse_pack_path(world) if world is not None and hasattr(store, "regional") else None
    if release is not None:
        found += store.regional(release[1], {*OPTIONAL_PACKS, *shared})
    return found
