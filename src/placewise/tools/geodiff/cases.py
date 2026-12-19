"""The functions asked, and their inputs: made with arithmetic alone, so every platform asks the
same questions. Edge cases come first: poles, the antimeridian, zone exceptions, bad values."""

import itertools

from placewise import geo
from placewise.geo import plus_codes

NAN, INF = float("nan"), float("inf")
EDGE_POINTS = [
    (0.0, 0.0), (90.0, 0.0), (-90.0, 0.0), (90.0, 123.0), (0.0, 180.0), (0.0, -180.0), (12.5, 179.9999999),
    (84.0, 10.0), (83.9999999, 10.0), (-80.0, 10.0), (-80.0000001, 10.0), (60.0, 5.0), (56.0, 3.0),
    (63.9999999, 2.9999999), (72.0, 8.9999999), (72.0, 9.0), (78.0, 21.0), (80.0, 33.0), (80.0, 42.0),
    (85.0511287798, -180.0), (85.06, 20.0), (-89.9999999, -45.0), (1e-9, -1e-9), (-0.0, -0.0),
    (40.6, 22.3), (-33.8688, 151.2093), (43.6425662, -79.3870568),
]  # fmt: skip
BAD_POINTS = [
    (91.0, 0.0),
    (-90.0000001, 0.0),
    (10.0, 181.0),
    (10.0, -540.0),
    (NAN, 0.0),
    (0.0, NAN),
    (INF, 0.0),
]
TEXTS = [
    "43.6425662, -79.3870568", "43.6425662 -79.3870568", "43.64°, -79.39°", "43°38′33.2″N 79°23′13.4″W",
    "43°38'33.2\"N, 79°23'13.4\"W", "43 38 33.2 N 79 23 13.4 W", "N 43° 38.5540', W 79° 23.2234'",
    "43.64257N 79.38706W", "79°23′13.4″W 43°38′33.2″N", "-33.8688, 151.2093", "43 38 33.2 -79 23 13.4",
    "-0 30 0, 10 0 0", "43,64 -79,39", "43,64; -79,39", "lat 43.64 lon -79.39", "(43.64, -79.39)",
    "geo:43.64,-79.39", "43.64,-79.39,120", "LONDON 1 2", "95, 10", "10, 200", "hello", "43.64", "",
    "43°38′N 43°38′N", "43 61 0 N 79 0 0 W", "1 2 3", "1e1, 2e1", "+43.64, +79.39", "-43.64 N 79.39 W",
    "17TPJ3008733442", "87M2JJR7+2V", "https://www.openstreetmap.org/#map=15/43.6426/-79.3871",
    "https://www.google.com/maps/@43.6425662,-79.3870568,15z", "https://x/?ll=1.5, 2", "https://example.org/",
    "https://www.openstreetmap.org/?mlat=43.6&mlon=-79.3",
    "https://www.google.com/maps/place/X/@43.6,-79.3,17z/data=!3d43.64!4d-79.39",
]  # fmt: skip
CODES = [
    "8FVC9G8F+6W", "8fvc9g8f+6w", "8FVC9G8F+6WX", "8FVC0000+", "8F000000+", "9G8F+6W", "8FVC9G8F+6", "", "+",
    "8FVC9G8F6W", "CFX30000+", "87C4VXX7+87C4VXX",
    "X2000000+", "2X000000+", " 8FVC9G8F+6W ", "8FVC9G8F+",
]  # fmt: skip
MGRS = [
    "17TPJ3008733442", "17T PJ 30087 33442", "17tpj3033", "17TPJ", "31NAA6602100000", "32VKM9999",
    "33XVG74594",
    "ZAH0000000000", "BAN1234", "17IPJ11", "61TPJ11", "17TPJ123", "17TZZ11", "17AAA11", "", "YZH5",
    "17TPJ300873344230087334421",
    "17TPJ123456789012", "ZAA12", "YUB17770380", "1NAA", "01NAA", "60NZF", "32XNJ12", "31VEK5", "17TNH",
    "BFR1414514145",
]  # fmt: skip
GEOHASHES = ["ezs42", "EZS42", "dpz8336uu2", "0", "zzzzzzzzzzzz", "", "a", "ezs42ezs42ezs42"]


CUT = [("8FVC0000+", 0.0, 0.0), ("8FVC9G8F+", 47.3655, 8.5245)]
# the grids' rules and limits: no such hemisphere or zone, and positions off the grid
FAR_UTM = [
    (17, "X", 5e5, 5e6), (0, "N", 5e5, 5e6), (17, "N", 9e6, 1e6), (17, "N", 5e5, -5e5), (17, "N", 5e5, 9.5e6),
    (17, "S", 5e5, 5e5), (17, "S", 5e5, 1.05e7), (17, "N", 1.2e6, 3e6), (17, "N", NAN, 3e6),
]  # fmt: skip
FAR_UPS = [
    ("N", 2e6, 2e6), ("Q", 2e6, 2e6), ("N", 1617746.282023, 1403754.916018), ("S", 5e5, 5e5), ("N", NAN, 2e6),
]  # fmt: skip
DEEP = [(43.6425662, -79.3870568, k) for k in (-1, 0, 13, 20, 24, 30, 31)]
BAD_TILES = [(0, 0, 24), (5, 7, 30), (0, 0, 31), (2, 0, 1), (-1, 0, 3), (0, 0, -1)]


def spread(n, offset=0):
    """n points over the globe by irrational steps, to 7 decimals."""
    out = []
    for i in range(offset, offset + n):
        lat = round(((i * 0.6180339887498949) % 1.0) * 180 - 90, 7)
        lon = round(((i * 0.7548776662466927) % 1.0) * 360 - 180, 7)
        out.append((lat, lon))
    return out


def _pairs(n):
    near = [(a, (max(-90, min(90, a[0] + 0.01)), a[1])) for a in EDGE_POINTS]
    edge = list(itertools.product(EDGE_POINTS, EDGE_POINTS[:12] + BAD_POINTS))
    far = list(zip(spread(n), spread(n, 5000), strict=True))
    return [(*a, *b) for a, b in edge + near + far]


def cases(n=400):
    """[(name, function, [arguments, ...])]: `name` is the public function's."""
    points = EDGE_POINTS + BAD_POINTS + spread(n)
    pairs = _pairs(n)
    heads = [0.0, 45.0, 90.0, 180.0, 270.0, 359.9, -30.0, 720.0]
    moves = [(*p, heads[i % 8], km) for i, p in enumerate(points) for km in (0.0, 1.5, 900.0, 15000.0)]
    moves += [(*p, 60.0, km) for p in points[::5] for km in (-1.5, -900.0, 20015.0, 45000.0)]
    moon = [(*p, 30.0, 100.0, 1737.4) for p in points[::5]]
    triples = [(*p[:4], *q) for p, q in zip(pairs, itertools.cycle(points), strict=False)]
    utm = [geo.to_utm_ups(*p) for p in EDGE_POINTS + spread(n)]
    ecef = [geo.to_ecef(*p, h) for p in EDGE_POINTS + spread(n // 4) for h in (0.0, 8848.0, -400.0, 2e7)]
    ecef += [
        (0.0, 0.0, 0.0),
        (6378137.0, 0.0, 0.0),
        (0.0, 0.0, 6356752.0),
        (1000.0, 0.0, 0.0),
        (20000.0, 5.0, 1.0),
    ]
    local = [(*p, 10.0, *q, 500.0) for p, q in zip(EDGE_POINTS * 4, spread(n), strict=False)]
    tiles = [(1 % 2**z, 2 % 2**z, z) for z in (0, 1, 2, 5, 12, 18, 22)] + [
        (2**z - 1, 2**z - 1, z) for z in (3, 18)
    ]
    mercator = [geo.to_web_mercator(*p) for p in EDGE_POINTS + spread(n)]
    full = [plus_codes.encode(*p) for p in EDGE_POINTS + spread(40)]
    nudged = [
        (c, p[0], p[1] + d)
        for c, p in zip(full, EDGE_POINTS + spread(40), strict=True)
        for d in (0, 0.01, 1.0)
    ]
    short = [(c[k:], lat, lon) for c, lat, lon in nudged for k in (4, 6)]
    lons = (0.0, 180.0, -180.0, 190.0, 540.0, -1e-13, NAN, INF)
    turns = [(h + d, k) for h in heads for d in (0, 11.25, 22.5) for k in (4, 8, 16, 5)]
    units = [(2.5, a, b) for a in ("m", "km", "mi", "nmi", "ft", "kn") for b in ("m", "ft", "mph")]
    return [
        ("haversine", geo.haversine, pairs),
        ("geodesic", geo.geodesic, pairs),
        ("equirectangular", geo.equirectangular, pairs),
        ("equirectangular", geo.equirectangular, [(*p, 1737.4) for p in pairs[::5]]),
        ("haversine", geo.haversine, [(*p, 1737.4) for p in pairs[::5]]),
        ("initial_bearing", geo.initial_bearing, pairs),
        ("final_bearing", geo.final_bearing, pairs),
        ("midpoint", geo.midpoint, pairs),
        ("along", geo.along, [(*p, f) for p in pairs[::3] for f in (0.0, 0.25, 1.0, 1.5, -0.5)]),
        ("destination", geo.destination, moves),
        ("destination", geo.destination, moon),
        ("cross_track", geo.cross_track, triples),
        ("cross_track", geo.cross_track, [(*t, 1737.4) for t in triples[::5]]),
        ("along_track", geo.along_track, triples),
        ("along_track", geo.along_track, [(*t, 1737.4) for t in triples[::5]]),
        ("to_utm", geo.to_utm, points + [(*p, z) for p in spread(60) for z in (1, 17, 31, 60, 0, 61)]),
        ("from_utm", geo.from_utm, [u for u in utm if u[0]] + FAR_UTM),
        ("to_ups", geo.to_ups, points),
        ("from_ups", geo.from_ups, [u[1:] for u in utm if not u[0]] + FAR_UPS),
        ("to_utm_ups", geo.to_utm_ups, points),
        ("from_utm_ups", geo.from_utm_ups, utm),
        ("to_mgrs", geo.to_mgrs, [(*p, k) for p in points for k in (0, 1, 5)] + [(0.0, 0.0, 6)]),
        ("from_mgrs", geo.from_mgrs, [(m, c) for m in MGRS for c in (True, False)]),
        ("to_ecef", geo.to_ecef, [(*p, h) for p in points for h in (0.0, 8848.0, -400.0)]),
        ("from_ecef", geo.from_ecef, ecef),
        ("ecef_to_enu", geo.ecef_to_enu, [(*x, *p, 10.0) for x, p in zip(ecef, points, strict=False)]),
        ("enu_to_ecef", geo.enu_to_ecef, [(100.0, -250.0, 30.0, *p, 10.0) for p in points]),
        ("aer", geo.aer, local),
        ("to_web_mercator", geo.to_web_mercator, points),
        ("from_web_mercator", geo.from_web_mercator, [*mercator, (3e7, 3e7)]),
        ("tile", geo.tile, [(*p, z) for p in points[:200] for z in (0, 1, 12, 22)] + DEEP),
        ("tile_bounds", geo.tile_bounds, tiles + BAD_TILES),
        ("quadkey", geo.quadkey, tiles + BAD_TILES),
        ("from_quadkey", geo.from_quadkey, [("",), ("0",), ("0313102310",), ("4",), ("3" * 22,)]),
        ("geohash_encode", geo.geohash_encode, [(*p, k) for p in points for k in (1, 5, 10, 12)] + DEEP),
        ("geohash_decode", geo.geohash_decode, [(g,) for g in GEOHASHES]),
        ("plus_code_encode", plus_codes.encode, [(*p, k) for p in points for k in (2, 8, 10, 11, 15, 7, 1)]),
        ("plus_code_decode", plus_codes.decode, [(c,) for c in CODES + full]),
        ("plus_code_is_valid", plus_codes.is_valid, [(c,) for c in CODES]),
        ("plus_code_is_short", plus_codes.is_short, [(c,) for c in CODES]),
        ("plus_code_is_full", plus_codes.is_full, [(c,) for c in CODES]),
        ("plus_code_shorten", plus_codes.shorten, [*nudged, *CUT]),
        ("plus_code_recover", plus_codes.recover_nearest, [*short, ("XX", 0.0, 0.0)]),
        ("parse", geo.parse, [(t,) for t in TEXTS]),
        ("format_dms", geo.format_dms, [(*p, k) for p in points for k in (0, 1, 4)]),
        ("format_decimal", geo.format_decimal, [(*p, k) for p in points for k in (0, 6)]),
        ("from_exif", geo.from_exif, [(((43, 1), (38, 1), (332, 10)), r) for r in ("N", "S", "w", "x")]),
        ("normalize_lon", geo.normalize_lon, [(v,) for v in lons]),
        ("validate", geo.validate, points),
        ("compass", geo.compass, turns),
        ("convert", geo.convert, units),
    ]  # fmt: skip
