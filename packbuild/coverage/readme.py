"""`python -m packbuild.coverage map`: placewise-data's README map and targeted-release banner.

placewise-data's git does not move in lockstep with releases, so its README says, at the top,
which release it is being updated for. One source of truth, `release.json` at its root:

    {"data_version": "2026.12", "placewise_version": "0.3.0", "status": "in progress"}

(`status`: "in progress", "frozen" or "published"). From it and the newest coverage report
(`coverage/computed/<data version>.json`, CalVer order) the command writes:

- `coverage/map.svg` (packbuild.coverage.worldmap), each country shaded by its grade
  (packbuild.coverage.grade);
- the README's `release` block (the banner) and `map` block (the map, its alt text, and the
  grades explained with their counts), between `<!-- name:begin -->` and `<!-- name:end -->`.

The outline is drawn from Natural Earth's admin-0 countries (the locked bytes, as packbuild's
builders read them: $PACKBUILD_ARCHIVE or the download cache) with `--redraw`, else read back from
the existing map, so regenerating and checking need no raw data. `--check` writes nothing and
fails when the map or either block is not what the inputs give now (placewise-data's CI).

Stdlib only unless --redraw.
"""

import argparse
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
    pct = round(100 * grading.THRESHOLD)
    when = doc.get("computed")
    run = f"data {doc['data_version']}" + (f", computed {when}" if when else "")
    alt = (
        f"World map of placewise's data quality by country for {run}: each country shaded from "
        f"light to dark blue by the deepest administrative level the packs answer for at least "
        f"{pct}% of its people (country only, admin 1, admin 2, admin 3), hatched where those "
        f"names are in a local language, grey where not measured"
    )
    rows = []
    for lv in (*grading.LEVELS, None):
        total = n.get((lv, False), 0) + n.get((lv, True), 0)
        rows.append(f"| {grading.LABELS[lv]} | {total} | {n.get((lv, True), 0)} |")
    return "\n".join([
        f"[![{alt}]({MAP})]({MAP})",
        "",
        f"*Data quality by country, from [`coverage/computed/{report_name}`](coverage/computed/{report_name})"
        f" ({run}). Open the map for each country's numbers on hover.*",
        "",
        f"A country's shade is the deepest admin level the packs answer (de facto) for at least {pct}% "
        f"of its people, every level above it included (`admin1:*`, `admin2:*`, `admin3:*` in the "
        f"report's `population_share`); hatched when that level is also named in a language of the "
        f"place's local-use list for {pct}% of them (`admin<n>:local`); grey when the report has no "
        f"number for it (no cell centre falls in it, or Natural Earth's unit is folded into another). "
        f"The grade is placewise's "
        f"`packbuild/coverage/grade.py`.",
        "",
        "| Grade | Countries and areas | Of which local names |",
        "|---|---|---|",
        *rows,
    ])  # fmt: skip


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
    return {MAP: svg, "README.md": readme}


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
    print(f"{'checked' if args.check else 'wrote'} {MAP} ({size:,} bytes) and README.md"
          + (f"; updated {', '.join(stale)}" if stale and not args.check else ""))  # fmt: skip
    return 0
