"""`python -m packbuild.coverage map`: placewise-data's README map and targeted-release banner.

placewise-data's git does not move in lockstep with releases, so its README says, at the top,
which release it is being updated for. One source of truth, `release.json` at its root:

    {"data_version": "2026.12", "placewise_version": "0.3.0", "status": "in progress"}

(`status`: "in progress", "frozen" or "published"). From it and the newest coverage report
(`coverage/computed/<data version>.json`, CalVer order) the command writes:

- `coverage/map.svg` (packbuild.coverage.worldmap), each country coloured by its level
  (packbuild.coverage.grade);
- `coverage/map-library.svg`, the same map for a nearest-point library (reverse_geocoder),
  modelled from the same report, shown under it with a table of both;
- `coverage/map.md`, what the map leaves out: the levels' rules, admin depth, local-language names
  and a row per country;
- the README's `release` block (the banner) and `map` block (the map, its alt text, and the
  levels with their counts), between `<!-- name:begin -->` and `<!-- name:end -->`.

The outline is drawn from Natural Earth's admin-0 countries (the locked bytes, as packbuild's
builders read them: $PACKBUILD_ARCHIVE or the download cache) with `--redraw`, else read back from
the existing map, so regenerating and checking need no raw data. `--check` writes nothing and
fails when the map, map.md or either block is not what the inputs give now (placewise-data's CI).

Stdlib only unless --redraw.
"""

import argparse
import html
import json
import re
import sys
from pathlib import Path

from . import grade as grading
from . import worldmap

STATUSES = ("in progress", "frozen", "published")
CALVER = re.compile(r"^(\d{4})\.(\d{2})(?:\.(\d+))?$")
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-.]?(?:a|b|rc|dev)\d*)?$")
MAP = "coverage/map.svg"
DETAILS = "coverage/map.md"
LIBRARY_MAP = "coverage/map-library.svg"
COLOURS = ("red", "orange", "yellow", "light blue", "dark blue", "light green", "dark green")  # FILLS
COMMAND = "python -m packbuild.coverage map"


def read_release(path):
    """release.json, checked: {"data_version", "placewise_version", "status"}."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(doc) != {"data_version", "placewise_version", "status"}:
        raise ValueError(f"{path}: expected exactly data_version, placewise_version and status")
    if not CALVER.match(doc["data_version"]):
        raise ValueError(f"{path}: data_version {doc['data_version']!r} is not CalVer (YYYY.MM[.N])")
    if not SEMVER.match(doc["placewise_version"]):
        raise ValueError(f"{path}: placewise_version {doc['placewise_version']!r} is not a version")
    if doc["status"] not in STATUSES:
        raise ValueError(f"{path}: status must be one of {', '.join(STATUSES)}")
    return doc


def _calver(path):
    m = CALVER.match(path.stem)
    return tuple(int(g or 0) for g in m.groups())


def latest_report(data):
    """The newest coverage/computed/<CalVer>.json of a placewise-data checkout."""
    found = [p for p in (Path(data) / "coverage" / "computed").glob("*.json") if CALVER.match(p.stem)]
    if not found:
        raise FileNotFoundError(f"no coverage/computed/<data version>.json in {data}")
    return max(found, key=_calver)


def banner(release):
    status = {
        "in progress": "in progress: not released yet",
        "frozen": "frozen: being released",
        "published": "published",
    }[release["status"]]
    return "\n".join(
        [
            f"> **Targeted release: data {release['data_version']} for placewise "
            f"{release['placewise_version']}** ({status})",
            ">",
            "> This repository's git does not move in lockstep with releases: its datasets, decisions,",
            "> coverage and map are being updated for the release above, whether or not it is out yet.",
            "> The packs themselves are the",
            "> [release assets](https://github.com/amolvenkataraman/placewise-data/releases).",
            "> Set in [`release.json`](release.json).",
        ]
    )


def map_block(doc, report_name, countries):
    grades = grading.grades(doc)
    n = worldmap.counts(countries, grades)
    share = worldmap.people(doc, countries, grades)
    pct = round(100 * grading.THRESHOLD)
    run = _run(doc)
    alt = (
        f"World map of what placewise answers by country for {run}, for at least {pct}% of each "
        "country's people: "
        + ", ".join(
            f"{c} {grading.LABELS[lv].lower()}" for lv, c in zip(grading.LEVELS, COLOURS, strict=True)
        )
    )
    rows = [
        f"| {grading.LABELS[lv]} | {grading.MEANINGS[lv]} | {n[lv]} | {100 * share[lv]:.1f}% |"
        for lv in reversed(grading.LEVELS)
    ]
    return "\n".join([
        f"[![{alt}]({MAP})]({MAP})",
        "",
        f"*What placewise answers, by country, from "
        f"[`coverage/computed/{report_name}`](coverage/computed/{report_name})"
        f" ({run}). Open the map for each country's level and extras on hover.*",
        "",
        f"A country's colour is what a lookup answers there (de facto) for at least {pct}% of its people. "
        f"Below the greens, light-green stripes mark {grading.SOME} or more of the {len(grading.EXTRAS)} "
        f"extras and dark-green stripes {grading.MOST} or more; {_worldwide(doc)} are available worldwide, "
        "so not counted. "
        f"How each level is decided, admin depth, names in local languages and every country's row are in "
        f"[`{DETAILS}`]({DETAILS}). The rules are placewise's `packbuild/coverage/grade.py`.",
        "",
        "| Level | What a lookup gives | Countries and areas | People |",
        "|---|---|---|---|",
        *rows,
        "",
        "### Compared with a nearest-point library",
        "",
        f"[![The same map for {grading.LIBRARY}, modelled: every country at most yellow, no extras]"
        f"({LIBRARY_MAP})]({LIBRARY_MAP})",
        "",
        f"What `{grading.LIBRARY}` and libraries like it (the nearest GeoNames point in a k-d tree) answer, "
        "modelled from the same report rather than measured: placewise's level capped at approximate, "
        "since the nearest point names the city, state and country, and no extras.",
        "",
        "| Level | placewise | Nearest-point library (modelled) |",
        "|---|---|---|",
        *_comparison(doc, countries, grades),
    ])  # fmt: skip


def _comparison(doc, countries, grades):
    theirs = {c: grading.library(g) for c, g in grades.items()}
    sides = [(worldmap.counts(countries, g), worldmap.people(doc, countries, g)) for g in (grades, theirs)]
    cell = lambda n, share, lv: f"{n[lv]} · {100 * share[lv]:.1f}%" if n[lv] else "none"  # noqa: E731
    return [
        f"| {grading.LABELS[lv]} | " + " | ".join(cell(n, share, lv) for n, share in sides) + " |"
        for lv in reversed(grading.LEVELS)
    ]


def _run(doc):
    when = doc.get("computed")
    return f"data {doc['data_version']}" + (f", computed {when}" if when else "")


def _md(text):
    return html.escape(str(text), quote=False).replace("|", "\\|")


def _share(value):
    return "–" if value is None else f"{100 * value:.0f}%"


def _official(doc):
    """The rule for official borders of any pack, where the report measures them."""
    if not {grading.STATE_SHARE, grading.TOWN_SHARE} & set(doc.get("keys", ())):
        return ""
    return (
        " In any other country, official states and official municipalities must each answer for "
        f"{round(100 * grading.THRESHOLD)}% or more of its people; borders drawn from other data don't count."
    )


ADMIN = {0: "country", 1: "admin 1", 2: "admin 2", 3: "admin 3"}
LOCAL = (("admin 1", "admin1:local"), ("admin 2", "admin2:local"), ("city", "locality:local"))


def details(doc, report_name, countries):
    """coverage/map.md: what the map leaves out, for every country on it."""
    grades = grading.grades(doc)
    n = worldmap.counts(countries, grades)
    share = worldmap.people(doc, countries, grades)
    entries = doc["worldviews"]["de_facto"]["countries"]
    shares = {c: (v or {}).get("population_share") for c, v in entries.items()}
    pop = {c: (v or {}).get("population") or 0 for c, v in entries.items()}
    world = doc.get("grid", {}).get("population") or sum(pop.values()) or 1
    pct = round(100 * grading.THRESHOLD)
    w = [
        "# Coverage by country: details behind the map",
        "",
        f"The map in the README colours each country by what a placewise lookup answers there, for at "
        f"least {pct}% of its people ({_run(doc)}, from [`computed/{report_name}`](computed/{report_name})). "
        "This file holds what the map leaves out: how each level is decided, admin depth, names in local "
        "languages, and every country's row.",
        "",
        "## The seven levels",
        "",
        "| Level | Colour | What a lookup gives | Countries | People |",
        "|---|---|---|---|---|",
        *(
            f"| {grading.LABELS[lv]} | `{worldmap.FILLS[lv]}` | {grading.MEANINGS[lv]} | {n[lv]} | "
            f"{100 * share[lv]:.1f}% |"
            for lv in reversed(grading.LEVELS)
        ),
        "",
        "How a country's level is decided, in order (the first rule that holds wins):",
        "",
        f"1. **No data**: the report has no number for it (no population cell falls in it), or admin 1 "
        f"answers for under {pct}% of its people.",
        f"2. **Accurate**: a city answers for {pct}% or more, and every point answers from official "
        "boundaries, the state or province (`"
        + "`, `".join(grading.OFFICIAL_ADMIN1)
        + "`) and the city (`"
        + "`, `".join(grading.CITY_OUTLINES)
        + f"`). **Some extras** with {grading.SOME} or {grading.MOST - 1} of the {len(grading.EXTRAS)} "
        f"extras below, **Most extras** with {grading.MOST} or more." + _official(doc),
        f"3. **Mostly accurate**: the country's admin 2 units are municipalities, the city, town or "
        f"village a person would name, and they answer for {round(100 * grading.MOSTLY)}% or more of its "
        "people. A nearest-point geocoder names the wrong one near their edges; these boundaries don't. "
        "State lines can still be Natural Earth's.",
        f"4. **Region only**: a city answers for under {pct}% of its people.",
        f"5. **Approximate**: a city answers for {pct}% or more, but with the known limits placewise's "
        "README lists: the city is the nearest GeoNames point rather than a municipal boundary, state "
        "lines are Natural Earth's 1:10m outlines, or (India) states and districts are unions of "
        "PIN-code areas.",
        "",
        "The countries whose admin 2 units are municipalities (from each source's record in "
        "[`research/admin2-sources.md`](../research/admin2-sources.md)); départements, Kreise, provinces "
        "and the like are not:",
        "",
        "| Code | Layer | Units |",
        "|---|---|---|",
        *(f"| {code} | `{layer}` | {units} |" for code, (layer, units) in grading.MUNICIPAL.items()),
        "",
        f"The extras: {', '.join(grading.EXTRAS)}. Counties and districts count when they answer for "
        f"{pct}% of people; metro areas and curated regions for {round(100 * grading.PRESENT)}% (less is "
        "a neighbour's metro area reaching over a border); postcode areas and parks when the packs hold "
        "any in the country. Below the greens, a country's extras show as stripes over its colour: "
        f"light green for {grading.SOME} or {grading.MOST - 1}, dark green for {grading.MOST} or more.",
        "",
        f"Available worldwide, so not counted: {_worldwide(doc)}. The world packs hold them for nearly every "
        "country; postcode points give the nearest code, not the area a place is in.",
        "",
        "Not counted as city boundaries: `world-towns`' built-up outlines (GHS-SMOD), which trace where "
        "buildings are rather than a city's legal limit.",
        "",
    ]
    measured = {c.code: shares.get(c.code) for c in countries if shares.get(c.code)}
    depth = {}
    for s in measured.values():
        d = grading.admin_depth(s)
        depth[d] = depth.get(d, 0) + 1
    w += [
        "## Admin depth",
        "",
        f"The deepest admin level placewise answers for {pct}% of a country's people, every level above "
        "it included.",
        "",
        "| Deepest level | Countries |",
        "|---|---|",
        *(f"| {ADMIN[d]} | {depth.get(d, 0)} |" for d in (3, 2, 1, 0)),
        "",
        "## Names in a local language",
        "",
        f"A level counts when {pct}% of the country's people get its name in a language of the place's "
        "local-use list in [`datasets/languages/`](../datasets/languages/), the region's legal standard. "
        "placewise downloads English names by default; these are the local names it can give when asked.",
        "",
        "| Level named locally | Countries | People |",
        "|---|---|---|",
    ]
    for label, key in LOCAL:
        hit = [c for c, s in measured.items() if (s.get(key) or 0.0) >= grading.THRESHOLD]
        w.append(f"| {label} | {len(hit)} | {100 * sum(pop.get(c, 0) for c in hit) / world:.1f}% |")
    w += [
        "",
        "## Every country",
        "",
        "Best first. Local names: the share of people whose admin 1, admin 2 and city come with a "
        "local-language name.",
        "",
        "| Country | Code | Level | Admin depth | City answered "
        "| Local names (admin 1 / admin 2 / city) | Extras |",
        "|---|---|---|---|---|---|---|",
    ]
    names = {c.code: worldmap.NAME_FIXES.get(c.code, c.name) for c in countries}
    order = sorted(names, key=lambda c: (-grades.get(c, grading.Grade(0)).level, names[c], c))
    for code in order:
        g, s = grades.get(code, grading.Grade(0)), measured.get(code)
        if not s:
            w.append(f"| {_md(names[code])} | {code} | {g.label} | – | – | – | – |")
            continue
        local = " / ".join(_share(s.get(key)) for _, key in LOCAL)
        extras = ", ".join(g.extras) or "none"
        w.append(
            f"| {_md(names[code])} | {code} | {g.label} | {ADMIN[grading.admin_depth(s)]} | "
            f"{_share(s.get('locality:*'))} | {local} | {extras} |"
        )
    w += ["", f"Generated by `{COMMAND}` with the map; do not edit by hand."]
    return "\n".join(w) + "\n"


def _worldwide(doc):
    return ", ".join(grading.worldwide(doc))


def replace_block(text, name, body):
    begin, end = f"<!-- {name}:begin", f"<!-- {name}:end -->"
    pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end), re.DOTALL)
    if not pattern.search(text):
        raise ValueError(f"README has no {begin} ... {end} block")
    marker = f"{begin} (generated by `{COMMAND}` from release.json and coverage/; do not edit) -->"
    return pattern.sub(lambda _: f"{marker}\n{body}\n{end}", text, count=1)


def generate(data, countries=None, report=None):
    """{relative path: new text} for a placewise-data checkout. `countries`: the outline (default:
    read back from the existing map)."""
    data = Path(data)
    release = read_release(data / "release.json")
    report = Path(report) if report else latest_report(data)
    doc = json.loads(report.read_text(encoding="utf-8"))
    if countries is None:
        existing = data / MAP
        if not existing.exists():
            raise FileNotFoundError(f"no {MAP} to read the outline from: pass --redraw")
        countries = worldmap.parse_outline(existing.read_text(encoding="utf-8"))
    svg = worldmap.render(countries, doc, release)
    readme = (data / "README.md").read_text(encoding="utf-8")
    readme = replace_block(readme, "release", banner(release))
    readme = replace_block(readme, "map", map_block(doc, report.name, countries))
    library = worldmap.render(countries, doc, release, library=True)
    files = {MAP: svg, LIBRARY_MAP: library, "README.md": readme}
    return {**files, DETAILS: details(doc, report.name, countries)}


def naturalearth_outline(cache_dir):
    from ..fetch import fetch, unzip
    from ..sources import url

    zipped = fetch(url("naturalearth", "countries"), cache_dir)
    return worldmap.outline_from_naturalearth(unzip(zipped) / f"{zipped.stem}.shp")


def main(argv=None):
    parser = argparse.ArgumentParser(prog=f"{COMMAND}", description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--data", type=Path, help="placewise-data checkout (default: beside the datasets folder)"
    )
    parser.add_argument(
        "--report", type=Path, help="coverage report (default: the newest in coverage/computed)"
    )
    parser.add_argument("--redraw", action="store_true", help="redraw the outline from Natural Earth")
    parser.add_argument("--cache-dir", type=Path, help="download cache for --redraw")
    parser.add_argument("--check", action="store_true", help="write nothing; fail when anything is stale")
    args = parser.parse_args(argv)
    if args.data is None:
        from .. import datasets

        args.data = datasets.root().parent
    countries = None
    if args.redraw:
        from ..fetch import DEFAULT_CACHE

        countries = naturalearth_outline(args.cache_dir or DEFAULT_CACHE)
    try:
        files = generate(args.data, countries, args.report)
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    stale = []
    for rel, text in files.items():
        path = args.data / rel
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        stale.append(rel)
        if not args.check:
            path.write_text(text, encoding="utf-8")
    if args.check and stale:
        print(
            f"stale: {', '.join(stale)} (run `{COMMAND}` in a placewise checkout and commit the result)",
            file=sys.stderr,
        )
        return 1
    size = len(files[MAP].encode("utf-8"))
    print(f"{'checked' if args.check else 'wrote'} {MAP} ({size:,} bytes), {DETAILS} and README.md"
          + (f"; updated {', '.join(stale)}" if stale and not args.check else ""))  # fmt: skip
    return 0
