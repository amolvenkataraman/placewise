"""The strips moved, in the `countries` and `admin1` layers alike, so the two still agree.

The first-level unit that gains a strip is the one of its new country the strip touches; a strip
along several is cut into squares of CELL degrees, each the nearest unit's."""

import dataclasses
import logging
from collections import defaultdict

import numpy as np
import shapely
from shapely import STRtree

from . import review, strips
from .rules import CRUMB, GRID, MIN_AREA
from .shapes import areal, from_features, polygons, sound, to_feature, union

log = logging.getLogger(__name__)
CELL = 0.01


@dataclasses.dataclass
class Report:
    """What a correction did: `moves` {(loser row, gainer row): ground}, `held` [review.Held],
    `strips` (strips.Strips) and the countries' `labels`."""

    strips: strips.Strips
    moves: dict
    held: list
    labels: list


def labels_of(columns):
    """What a countries row is called here: its alpha-2, or its id where several units share one code
    or it has none ("ne:KAB")."""
    return [
        code if ident.startswith("iso:") and code else ident
        for ident, code in zip(columns["id"], columns["iso2"], strict=True)
    ]


def move(countries, admin1, worldviews, cities, official):
    """({row: outline} of countries, the same of admin1, Report) from (columns, geometries) of each
    polygon layer and (points, codes, names) of the cities."""
    columns, geoms = countries
    labels = labels_of(columns)
    codes = ["" if ":" in x else x for x in labels]
    geoms = sound(geoms)
    found = strips.find(geoms, codes, worldviews, official)
    moves, held = review.review(found, geoms, codes, labels, official, cities)
    # undecided ground smaller than a crumb is where two lines part by just rules.AGREE_KM
    undecided = [p for g in found.undecided.values() for p in polygons(g) if p.area > CRUMB]
    closed = [*undecided, *(h.ground for h in held)]
    if (zone := strips.disputed(worldviews)) is not None:
        closed.append(zone)
    moves = review.tidy(geoms, moves, closed)
    new = _apply(geoms, {(n, c): [g] for (n, c), g in moves.items()})
    a_columns, a_geoms = admin1
    row_of = {a3: i for i, a3 in enumerate(columns["adm0_a3"])}
    owner = [row_of.get(a3, -1) for a3 in a_columns["adm0_a3"]]
    new_units = _units(sound(a_geoms), owner, moves)
    return new, new_units, Report(found, moves, held, labels)


def _apply(geoms, moves):
    """{row: outline} of the rows `moves` {(loser, gainer): [ground, ...]} change."""
    lose, gain = defaultdict(list), defaultdict(list)
    for (n, c), grounds in moves.items():
        if n >= 0:
            lose[n] += grounds
        if c >= 0:
            gain[c] += grounds
    return {i: _redraw(geoms[i], lose[i], gain[i]) for i in sorted({*lose, *gain})}


def _redraw(geom, lose, gain):
    """`geom` without `lose` and with `gain`; outlines neither touches keep every vertex and their
    order, and no hairline hole is left where a strip joins."""
    parts = polygons(geom)
    changed = union([*lose, *gain])
    shapely.prepare(changed)
    touched = [bool(changed.dwithin(p, 1e-6)) for p in parts]
    body = union(p for p, hit in zip(parts, touched, strict=True) if hit)
    if lose:
        body = areal(shapely.difference(body, union(lose), grid_size=GRID))
    if gain:
        body = union([body, *gain])
    kept = [p for p, hit in zip(parts, touched, strict=True) if not hit]
    return shapely.MultiPolygon(kept + [_whole(p) for p in polygons(body) if p.area > MIN_AREA / 10])


def _whole(p):
    holes = [h for h in p.interiors if shapely.Polygon(h).area > MIN_AREA / 10]
    return p if len(holes) == len(p.interiors) else shapely.Polygon(p.exterior, holes)


def _units(geoms, owner, moves):
    """{row: outline} of the admin1 rows a move changes; `owner`: each row's countries row, or -1."""
    of, tree = defaultdict(list), STRtree(geoms)
    for a, i in enumerate(owner):
        of[i].append(a)
    changes = defaultdict(list)
    for (n, c), ground in moves.items():
        pieces = polygons(ground)
        hits = defaultdict(list)
        for k, a in zip(*tree.query(pieces, predicate="intersects").tolist(), strict=True):
            if owner[a] == n:
                hits[a].append(k)
        for a, ks in sorted(hits.items()):
            changes[a, -1].append(shapely.MultiPolygon([pieces[k] for k in sorted(ks)]))
        if of[c]:
            for a, piece in _nearest(ground, np.asarray(of[c]), geoms):
                changes[-1, a].append(piece)
    return _apply(geoms, changes)


def _nearest(ground, rows, geoms):
    """(row, piece) pairs that share `ground` out among the units `rows`."""
    units = geoms[rows]
    tree = STRtree(units)
    for p in polygons(ground):
        near = np.sort(tree.query(p, predicate="dwithin", distance=1e-6))
        if len(near) == 0:
            near = np.sort(tree.query_nearest(p))[:1]
        if len(near) == 1:
            yield int(rows[near[0]]), p
            continue
        x0, y0, x1, y1 = np.floor(np.asarray(p.bounds) / CELL).astype(int).tolist()
        squares = [shapely.box(x * CELL, y * CELL, (x + 1) * CELL, (y + 1) * CELL)
                   for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]  # fmt: skip
        pieces = [areal(g) for g in shapely.intersection(p, np.asarray(squares, dtype=object))]
        shares = defaultdict(list)
        for g in pieces:
            if not g.is_empty and g.area > 0:
                shares[int(near[np.argmin(shapely.distance(g.centroid, units[near]))])].append(g)
        for k, share in sorted(shares.items()):
            yield int(rows[k]), union(share)


def correct(countries, admin1, worldviews, cities, official):
    """(countries, admin1, Report): the LayerData with their borders corrected (packbuild.borders).
    Both name the sources of the lines used."""
    cols = cities.columns
    towns = (shapely.points(np.asarray(cities.lon, float), np.asarray(cities.lat, float)),
             cols["country"], cols["name"])  # fmt: skip
    new, units, report = move(
        (countries.columns, from_features(countries.features)),
        (admin1.columns, from_features(admin1.features)),
        from_features(worldviews.features), towns, official,
    )  # fmt: skip
    used = sources(report, official)

    def redrawn(layer, changed):
        features = [to_feature(changed[i], f) if i in changed else f for i, f in enumerate(layer.features)]
        return dataclasses.replace(
            layer, features=features, sources=tuple(dict.fromkeys((*layer.sources, *used)))
        )

    log.info("borders: %d strips moved, %d held, %d countries and %d admin-1 units redrawn",
             len(report.moves), len(report.held), len(new), len(units))  # fmt: skip
    return redrawn(countries, new), redrawn(admin1, units), report


def sources(report, official):
    """The source ids of the lines the moves followed, sorted."""
    taken = {report.strips.taken[min(k), max(k)] for k in report.moves}
    return sorted({official.sources[report.labels[i]] for i in taken})
