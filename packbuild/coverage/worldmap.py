"""placewise-data's README map, `coverage/map.svg`: the world in the Equal Earth projection, each
country coloured by what placewise answers there (packbuild.coverage.grade, seven levels) from a
coverage report, with thin green stripes over a country below the greens that has extras.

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

# one colour per level (packbuild.coverage.grade), worst to best: red, orange, yellow, light blue,
# dark blue, light green, dark green, as placewise-data's maintainer chose; the label under each
# swatch names it
FILLS = {0: "#d1352b", 1: "#ef8628", 2: "#f3c234", 3: "#8cc3ee", 4: "#2a5fb8", 5: "#7fc466", 6: "#1d6b37"}
# extras below the greens: thin stripes in the greens' colours, 15% of the area, so the level's
# colour still dominates
HATCH = {"some": FILLS[5], "most": FILLS[6]}
STRIPE, PITCH = 2.4, 16  # map units
INK = "#1b1b1b"
MUTED = "#555555"
# Natural Earth names the map corrects: NAME_EN for ne:PGA is "Wake Island", but the row is the
# Spratly Islands (packbuild.worldviews.ne_names)
NAME_FIXES = {"PGA": "Spratly Islands"}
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
    return [Country(c, NAME_FIXES.get(c, names[c]), country_path(rings[c])) for c in sorted(rings)]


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


def _title(country, g):
    text = f"{country.name} ({country.code}): {g.label}. {g.why[0].upper()}{g.why[1:]}."
    if g.extras:
        text += f" Has: {', '.join(g.extras)}."
    if g.missing:
        text += f" Missing: {', '.join(g.missing)}."
    return text


def _who(library):
    return f"{grading.LIBRARY} (modelled)" if library else "a placewise lookup"


def _class(g):
    return f"v{g.level}" + (f" h{g.hatch[0]}" if g.hatch else "")


def _pattern(pid, base, stripe):
    return (
        f'<pattern id="{pid}" width="{PITCH}" height="{PITCH}" patternUnits="userSpaceOnUse" '
        f'patternTransform="rotate(45)"><rect width="{PITCH}" height="{PITCH}" fill="{base}"/>'
        f'<rect width="{STRIPE}" height="{PITCH}" fill="{stripe}"/></pattern>'
    )


def counts(countries, grades):
    """{level: number of countries on the map}, every level present."""
    out = dict.fromkeys(grading.LEVELS, 0)
    for c in countries:
        out[grades.get(c.code, grading.Grade(0)).level] += 1
    return out


def people(doc, countries, grades):
    """{level: share of the world's people}, over the countries on the map."""
    entries = doc["worldviews"]["de_facto"]["countries"]
    pop = {c: (v or {}).get("population") or 0 for c, v in entries.items()}
    world = doc.get("grid", {}).get("population") or sum(pop.values()) or 1
    out = dict.fromkeys(grading.LEVELS, 0.0)
    for c in countries:
        out[grades.get(c.code, grading.Grade(0)).level] += pop.get(c.code, 0) / world
    return out


def _stat(n, share):
    if not n:
        return "none yet"
    return f"{n} {'country' if n == 1 else 'countries'} · {100 * share:.1f}% of people"


def render(countries, doc, release, library=False):
    """The SVG text of the map: `countries` ([Country]), the coverage report `doc`, `release`
    (release.json). `library`: the map of what a nearest-point library answers instead
    (grade.library), modelled from the same report."""
    grades = grading.grades(doc)
    if library:
        grades = {c: grading.library(g) for c, g in grades.items()}
    x0, y0, x1, y1 = _bounds(countries)
    x0, y0, x1 = x0 - MARGIN, y0 - MARGIN, x1 + MARGIN
    top = y0 - 96  # the heading above the map
    width, height = x1 - x0, y1 + MARGIN - top + 236
    n, share = counts(countries, grades), people(doc, countries, grades)
    on_map = [grades.get(c.code, grading.Grade(0)) for c in countries]
    hatches = sorted({(g.level, g.hatch) for g in on_map if g.hatch})
    when = doc.get("computed")
    run = f"data {doc['data_version']}" + (f", computed {when}" if when else "")
    pct = round(100 * grading.THRESHOLD)
    heading = f"What {'a nearest-point library' if library else 'placewise'} answers, by country"
    target = (
        f"Targeted release: data {release['data_version']} for placewise {release['placewise_version']}"
        f" ({release['status']})"
    )
    sub = f"For at least {pct}% of each country's people · {run} · {target}"
    if library:
        sub = f"{grading.LIBRARY}, the nearest GeoNames point: modelled from the same report, not measured"
        sub += f" · {run}"
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {top} {width} {height}" '
        f'width="{width // 2}" height="{height // 2}" role="img" aria-labelledby="map-title map-desc">',
        f'<title id="map-title">{html.escape(heading)} ({html.escape(run)})</title>',
        f'<desc id="map-desc">Each country is coloured by what {_who(library)} answers there for at '
        f"least {pct}% of its people, on seven levels: "
        + ", ".join(grading.LABELS[lv].lower() for lv in grading.LEVELS)
        + ", from red to dark green; green stripes mark the extras of a country below the greens. "
        + "Generated by python -m packbuild.coverage map. "
        + f"{html.escape(target)}.</desc>",
        "<style>",
        f"text{{{FONT};fill:{INK}}}",
        ".s{fill:" + MUTED + "}",
        "path{stroke:#fff;stroke-width:0.7;stroke-linejoin:round}",
        "path:hover{stroke:" + INK + ";stroke-width:1.8}",
        *(f".v{lv}{{fill:{FILLS[lv]}}}" for lv in grading.LEVELS),
        *(f".v{lv}.h{h[0]}{{fill:url(#p{lv}{h[0]})}}" for lv, h in hatches),
        "</style>",
        "<defs>",
        *(_pattern(f"p{lv}{h[0]}", FILLS[lv], HATCH[h]) for lv, h in hatches),
        *(_pattern(f"k{h[0]}", "#fff", HATCH[h]) for h in ({} if library else HATCH)),
        "</defs>",
        f'<rect x="{x0}" y="{top}" width="{width}" height="{height}" fill="#fff"/>',
        f'<text x="{x0 + MARGIN}" y="{top + 44}" font-size="34" font-weight="700">'
        f"{html.escape(heading)}</text>",
        f'<text class="s" x="{x0 + MARGIN}" y="{top + 78}" font-size="20">{html.escape(sub)}</text>',
        '<g id="countries">',
    ]
    for c in countries:
        g = grades.get(c.code, grading.Grade(0, why="not in the coverage report"))
        name = NAME_FIXES.get(c.code, c.name)
        out.append(
            f'<path id="c-{c.code}" data-name="{html.escape(name)}" class="{_class(g)}" d="{c.d}">'
            f"<title>{html.escape(_title(Country(c.code, name, c.d), g))}</title></path>"
        )
    out.append("</g>")
    # legend: one column per level under the map, worst to best: a bar, the label, the count;
    # then the two stripes
    col = (width - 2 * MARGIN) / len(grading.LEVELS)
    out.append(f'<g id="legend" transform="translate({x0 + MARGIN} {y1 + MARGIN + 28})">')
    for i, lv in enumerate(grading.LEVELS):
        x = round(i * col)
        out.append(f'<rect x="{x}" y="0" width="{round(col) - 14}" height="22" rx="3" fill="{FILLS[lv]}"/>')
        out.append(f'<text x="{x}" y="54" font-size="22" font-weight="600">{grading.LABELS[lv]}</text>')
        stat = _stat(n[lv], share[lv]).split(" · ")
        for k, line in enumerate(stat):
            out.append(f'<text class="s" x="{x}" y="{82 + 24 * k}" font-size="18">{line}</text>')
    if library:
        out.append(
            '<text class="s" x="0" y="152" font-size="19">No extras: the library answers only the nearest '
            "point&#x27;s name, admin 1, admin 2 and country code</text>"
        )
        out += ["</g>", "</svg>"]
        return "\n".join(out) + "\n"
    x = 0
    for h, text in (("some", "2 or 3 extras"), ("most", "4 or more extras")):
        k = sum(1 for g in on_map if g.hatch == h)
        label = f"{text} ({k} {'country' if k == 1 else 'countries'} below the greens)"
        out.append(
            f'<rect x="{x}" y="132" width="60" height="26" rx="3" fill="url(#k{h[0]})" '
            'stroke="#999" stroke-width="1"/>'
        )
        out.append(f'<text x="{x + 72}" y="152" font-size="19">Stripes: {label}</text>')
        x += 72 + 11 * len(label) + 120
    every = ", ".join(grading.worldwide(doc))
    out.append(f'<text class="s" x="0" y="192" font-size="19">Worldwide, not counted: {every}</text>')
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"
