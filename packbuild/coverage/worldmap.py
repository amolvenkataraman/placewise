"""placewise-data's README map, `coverage/map.svg`: the world in the Equal Earth projection, each
country shaded by its data-quality grade (packbuild.coverage.grade) from a coverage report.

The outline is Natural Earth's 1:10m admin-0 countries (public domain), de facto, projected and
generalised heavily (Douglas-Peucker to SIMPLIFY map units, rings smaller than MIN_AREA dropped;
a country whose every ring vanishes is drawn as a dot) to integer coordinates. Antarctica is left
out (the report does not measure it). The SVG is a pure function of the outline, the report and
release.json, so the same inputs give the same bytes; `parse_outline` reads the outline back from
a map, so the map can be redrawn and checked without the Natural Earth file (placewise-data's CI).

Equal Earth: Šavrič, Patterson and Jenny (2018), "The Equal Earth map projection", International
Journal of Geographical Information Science 33(3), doi:10.1080/13658816.2018.1504949.

Stdlib only, except `outline_from_naturalearth`, which reads the shapefile.
"""

import html
import math
import re
from dataclasses import dataclass

from . import grade as grading

WIDTH = 2000  # map units across the whole projected world; the SVG displays at half
SIMPLIFY = 1.6  # Douglas-Peucker tolerance, map units
MIN_AREA = 14.0  # rings smaller than this (map units²) are dropped
DOT = 3  # radius of the dot drawn for a country too small to keep a ring
MARGIN = 12
LEFT_OUT = {"AQ"}  # Antarctica: not measured, and it would double the map's height

# ordinal sequential blues, light to dark (colour-blind safe: one hue, monotone lightness, the light
# end at 2:1 against white); grey for not measured
FILLS = {None: "#d4d4d4", 0: "#84b9f3", 1: "#338ced", 2: "#1b64be", 3: "#0e3d7e"}
INK = "#1f1f1f"
MUTED = "#5c5c5c"
FONT = "font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"

_A1, _A2, _A3, _A4 = 1.340264, -0.081106, 0.000893, 0.003796
_M = math.sqrt(3) / 2
_XMAX = math.pi / (_M * _A1)  # x at lon 180, lat 0


def equal_earth(lat, lon):
    """(x, y) of a point in radians-scaled Equal Earth units (sphere of radius 1), y up."""
    lam = math.radians(lon)
    theta = math.asin(_M * math.sin(math.radians(lat)))
    t2 = theta * theta
    t6 = t2 * t2 * t2
    x = lam * math.cos(theta) / (_M * (_A1 + 3 * _A2 * t2 + t6 * (7 * _A3 + 9 * _A4 * t2)))
    y = theta * (_A1 + _A2 * t2 + t6 * (_A3 + _A4 * t2))
    return x, y


def to_map(lat, lon):
    """Integer map units, origin at the projection's centre, y down."""
    x, y = equal_earth(lat, lon)
    k = WIDTH / (2 * _XMAX)
    return round(x * k), round(-y * k)


def _area(ring):
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1], strict=True))


def _dp(points, tol):
    """Douglas-Peucker of an open polyline, endpoints kept."""
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = points[a], points[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best, far = -1.0, None
        for i in range(a + 1, b):
            px, py = points[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / norm if norm else math.hypot(px - ax, py - ay)
            if d > best:
                best, far = d, i
        if far is not None and best > tol:
            keep[far] = True
            stack += [(a, far), (far, b)]
    return [p for p, k in zip(points, keep, strict=True) if k]


def simplify_ring(ring, tol=SIMPLIFY):
    """A closed ring (list of integer points, not repeated at the end) generalised; [] when it
    collapses."""
    pts = [p for i, p in enumerate(ring) if i == 0 or p != ring[i - 1]]
    while len(pts) > 1 and pts[-1] == pts[0]:
        pts.pop()
    if len(pts) < 3:
        return []
    far = max(range(len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
    if far == 0:
        return []
    out = _dp(pts[: far + 1], tol)[:-1] + _dp(pts[far:] + pts[:1], tol)[:-1]
    return out if len(out) >= 3 else []


def _num(values):
    """Integers joined compactly: a minus sign separates as well as a space."""
    out = []
    for v in values:
        s = str(v)
        out.append(s if (not out or s.startswith("-")) else " " + s)
    return "".join(out)


def ring_path(ring):
    (x0, y0), rest = ring[0], ring[1:]
    steps = []
    px, py = x0, y0
    for x, y in rest:
        steps += [x - px, y - py]
        px, py = x, y
    return f"M{_num([x0, y0])}l{_num(steps)}z"


def dot_path(x, y, r=DOT):
    return f"M{_num([x - r, y])}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0z"


def country_path(rings):
    """The SVG path data of one country from its rings (lists of (lat, lon)): every ring that
    survives generalisation, else a dot at the centre of the largest one."""
    projected = [[to_map(lat, lon) for lat, lon in ring] for ring in rings]
    kept = []
    for ring in projected:
        s = simplify_ring(ring)
        if s and abs(_area(s)) >= MIN_AREA:
            kept.append(s)
    if kept:
        return "".join(ring_path(r) for r in kept)
    largest = max(projected, key=lambda r: abs(_area(r)) if len(r) > 2 else 0)
    xs, ys = [p[0] for p in largest], [p[1] for p in largest]
    return dot_path(round((min(xs) + max(xs)) / 2), round((min(ys) + max(ys)) / 2))


@dataclass(frozen=True)
class Country:
    code: str  # the coverage report's code: ISO alpha-2, else Natural Earth's ADM0_A3
    name: str
    d: str  # SVG path data, map units


def outline_from_naturalearth(shp_path):
    """[Country] from Natural Earth's admin-0 countries shapefile, coded as the coverage report
    codes them (packbuild.sources.naturalearth.countries: "iso:XX" -> XX, "ne:ABC" -> ABC);
    Antarctica left out. Several features with one code are merged."""
    from ..sources import naturalearth

    layer = naturalearth.countries(shp_path)
    names, rings = {}, {}
    for feature, fid, name in zip(layer.features, layer.columns["id"], layer.columns["name"], strict=True):
        code = fid.split(":", 1)[1]
        if code in LEFT_OUT:
            continue
        names.setdefault(code, name)
        rings.setdefault(code, []).extend(ring for o in feature.outlines for ring in o.rings)
    return [Country(c, names[c], country_path(rings[c])) for c in sorted(rings)]


_PATH = re.compile(r'<path id="c-([^"]+)" data-name="([^"]*)" class="[^"]*" d="([^"]*)"')


def parse_outline(svg):
    """[Country] read back from a map this module drew."""
    return [Country(c, html.unescape(n), d) for c, n, d in _PATH.findall(svg)]


def _points(d):
    """The points a path this module drew passes through (a dot: its bounding corners)."""
    for sub in d.split("M")[1:]:
        cmd = "l" if "l" in sub else "a"
        start, rest = sub.split(cmd, 1)
        x, y = (int(v) for v in re.findall(r"-?\d+", start))
        if cmd == "a":
            r = int(re.match(r"\d+", rest).group(0))
            yield from ((x, y - r), (x + 2 * r, y + r))
            continue
        yield x, y
        nums = [int(v) for v in re.findall(r"-?\d+", rest)]
        for dx, dy in zip(nums[::2], nums[1::2], strict=True):
            x, y = x + dx, y + dy
            yield x, y


def _bounds(countries):
    pts = [p for c in countries for p in _points(c.d)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _pct(x):
    return "no data" if x is None else f"{100 * x:.1f}%"


def _title(country, g, shares):
    shares = shares or {}
    if g.level is None:
        return f"{country.name} ({country.code}): not measured (the coverage report has no number for it)"
    parts = ", ".join(f"admin {n} {_pct(shares.get(grading.key(n)))}" for n in grading.LEVELS[1:])
    local = _pct(shares.get(grading.key(g.level, "local")))
    names = "; names in a local language" if g.local else ""
    return (
        f"{country.name} ({country.code}): {g.label}{names}. People covered: {parts}; "
        f"admin {g.level} named in a local language {local}"
    )


def _class(g):
    return "na" if g.level is None else f"g{g.level}" + (" l" if g.local else "")


def counts(countries, grades):
    """{(level, local): number of countries on the map}."""
    out = {}
    for c in countries:
        g = grades.get(c.code, grading.Grade(None))
        out[(g.level, g.local)] = out.get((g.level, g.local), 0) + 1
    return out


def render(countries, doc, release):
    """The SVG text of the map: `countries` ([Country]), the coverage report `doc`, `release`
    (release.json)."""
    grades = grading.grades(doc)
    shares = {
        c: (v or {}).get("population_share") for c, v in doc["worldviews"]["de_facto"]["countries"].items()
    }
    x0, y0, x1, y1 = _bounds(countries)
    x0, y0, x1 = x0 - MARGIN, y0 - MARGIN, x1 + MARGIN
    legend_h = 150
    width, height = x1 - x0, y1 + MARGIN - y0 + legend_h
    n = counts(countries, grades)
    when = doc.get("computed")
    run = f"data {doc['data_version']}" + (f", computed {when}" if when else "")
    block = doc.get("grid", {}).get("block")
    cells = f", {block} km cells" if block else ""
    heading = f"placewise data quality by country · coverage of {run}{cells}"
    target = (
        f"Targeted release: data {release['data_version']} for placewise {release['placewise_version']}"
        f" ({release['status']})"
    )
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {width} {height}" '
        f'width="{width // 2}" height="{height // 2}" role="img" aria-labelledby="map-title map-desc">',
        f'<title id="map-title">{html.escape(heading)}</title>',
        f'<desc id="map-desc">Each country is shaded by the deepest administrative level placewise\'s '
        f"packs answer for at least {round(100 * grading.THRESHOLD)}% of its people (country only, admin 1, "
        f"admin 2, admin 3); hatching marks names in a local language at that level. Generated by "
        f"python -m packbuild.coverage map. {html.escape(target)}.</desc>",
        "<style>",
        f"text{{{FONT};fill:{INK}}}",
        ".s{fill:" + MUTED + "}",
        "path{stroke:#fff;stroke-width:0.8;stroke-linejoin:round}",
        "path:hover{stroke:" + INK + ";stroke-width:1.6}",
        f".na{{fill:{FILLS[None]}}}",
        *(f".g{lv}{{fill:{FILLS[lv]}}}.g{lv}.l{{fill:url(#h{lv})}}" for lv in grading.LEVELS),
        "</style>",
        "<defs>",
        *(
            f'<pattern id="h{lv}" width="8" height="8" patternUnits="userSpaceOnUse" '
            f'patternTransform="rotate(45)"><rect width="8" height="8" fill="{FILLS[lv]}"/>'
            f'<rect width="2.5" height="8" fill="#fff" fill-opacity="0.75"/></pattern>'
            for lv in grading.LEVELS
        ),
        "</defs>",
        f'<rect x="{x0}" y="{y0}" width="{width}" height="{height}" fill="#fff"/>',
        '<g id="countries">',
    ]
    for c in countries:
        g = grades.get(c.code, grading.Grade(None))
        out.append(
            f'<path id="c-{c.code}" data-name="{html.escape(c.name)}" class="{_class(g)}" d="{c.d}">'
            f"<title>{html.escape(_title(c, g, shares.get(c.code)))}</title></path>"
        )
    out.append("</g>")
    # legend: one row of swatches under the map
    ly = y1 + MARGIN + 20
    out.append(f'<g id="legend" transform="translate({x0 + MARGIN} {ly})">')
    out.append(f'<text y="22" font-size="26" font-weight="600">{html.escape(heading)}</text>')
    pct = round(100 * grading.THRESHOLD)
    out.append(
        f'<text class="s" y="54" font-size="20">Deepest admin level answered for ≥{pct}% of a '
        f"country's people · hatched: named in a local language there (≥{pct}%) · "
        f"{html.escape(target)}</text>"
    )
    x = 0
    for lv in (*grading.LEVELS, None):
        plain = n.get((lv, False), 0)
        local = n.get((lv, True), 0)
        label = grading.LABELS[lv].split(" (")[0]
        tail = f" ({local} hatched)" if local else ""
        text = f"{label}: {plain + local}{tail}"
        out.append(f'<rect x="{x}" y="76" width="34" height="26" rx="3" fill="{FILLS[lv]}"/>')
        out.append(f'<text x="{x + 44}" y="97" font-size="22">{html.escape(text)}</text>')
        x += 44 + 12 * len(text) + 40
    out.append(f'<rect x="{x}" y="76" width="34" height="26" rx="3" fill="url(#h1)"/>')
    out.append(f'<text x="{x + 44}" y="97" font-size="22">local-language names</text>')
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"
