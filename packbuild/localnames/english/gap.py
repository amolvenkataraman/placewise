"""The English-name gap, measured on every data release (placewise-data coverage/computed/
<version>.json, `english_names`; `python -m packbuild.coverage english`): each named feature of
the names table in one class (english.fallback.classify),

- `english`: an English display name from a source (CLDR, Wikidata, GeoNames, a national
  gazetteer, the curated overrides); `english_by_name_and_place` counts those
  english.nearby linked;
- `source`: no English name; its English fallback is a source's romanisation;
- `romanized`: no English name; its fallback is the build's (`romanized:<scheme>`);
- `latin`: no English name and no fallback needed: the name it shows is in Latin script;
- `missing`: no English name, shown in another script, and no fallback,

counted in features and in people (the features' own population, the packs' `population`
column: 0 where a layer has none), per country (the feature's country, "" for none) and in all.
"""

import json
from collections import defaultdict

from . import fallback, nearby

SECTION = "english_names"
DEFINITIONS = {
    "features": "named features of the names table, by class (english.fallback.classify)",
    "population": "the sum of those features' own population (the packs' population column; 0 where none)",
    "english": "an English display name from a source",
    "english_by_name_and_place": "of `english`, those whose English name came by linking on name and place",
    "source": "no English name; the English fallback is a source's romanisation (kind transliteration)",
    "romanized": "no English name; the English fallback is the build's romanisation (romanized:<scheme>)",
    "latin": "no English name; the name shown is in Latin script",
    "missing": "no English name, shown in another script, no fallback",
}


def _empty():
    return {"features": dict.fromkeys(fallback.CLASSES, 0), "population": dict.fromkeys(fallback.CLASSES, 0),
            "english_by_name_and_place": 0}  # fmt: skip


def measure(names_path, feats, candidates_path=None):
    """The section: {"definitions", "classes", "world", "countries"} from a names table, the
    features (packbuild.localnames.features.load) and, optionally, the candidate table (to count
    the English names english.nearby found)."""
    from ..candidates import read
    from ..ship.tables import read_table

    index = feats.index()
    linked = set()
    if candidates_path is not None:
        linked = {r["fid"] for r in read(candidates_path) if r["method"] == nearby.METHOD}
    world, countries = _empty(), defaultdict(_empty)
    for (pack, layer, ident), _region, entries in read_table(names_path):
        fid = f"{pack}/{layer}/{ident}"
        r = index.get(fid)
        country = feats.country[r] if r is not None else ""
        people = int(feats.population[r] or 0) if r is not None else 0
        cls = fallback.classify(entries)
        for d in (world, countries[country]):
            d["features"][cls] += 1
            d["population"][cls] += people
            d["english_by_name_and_place"] += cls == fallback.ENGLISH and fid in linked
    return {
        "definitions": DEFINITIONS,
        "classes": list(fallback.CLASSES),
        "world": world,
        "countries": dict(sorted(countries.items())),
    }


def _share(d, cls, key="features"):
    total = sum(d[key].values())
    return d[key][cls] / total if total else 0.0


def markdown(section, n=20):
    """The section as markdown: the world's line and the countries with the most features without
    an English name."""
    w = section["world"]
    head = ("Country", "Features", "English", "Source romanisation", "Build romanisation",
            "Latin, no English", "Missing", "People without English")  # fmt: skip
    rows = [
        "## English names",
        "",
        'Named features by where their English comes from (`english_names`; docs/naming.md, "English',
        'fallback"):',
        "",
        "| " + " | ".join(head) + " |",
        "|---" + "|---:" * (len(head) - 1) + "|",
    ]

    def line(name, d):
        f, p = d["features"], d["population"]
        total = sum(f.values())
        without = sum(p[c] for c in fallback.CLASSES if c != fallback.ENGLISH)
        people = sum(p.values())
        share = f"{without / people:.1%}" if people else "-"
        cells = " | ".join(f"{f[c]:,}" for c in fallback.CLASSES)
        return f"| {name} | {total:,} | {cells} | {share} |"

    rows.append(line("World", w))
    worst = sorted(
        section["countries"].items(),
        key=lambda kv: (-sum(v for c, v in kv[1]["features"].items() if c != fallback.ENGLISH), kv[0]),
    )
    rows.extend(line(cc or "(none)", d) for cc, d in worst[:n])
    rows += ["", f"English names found by linking on name and place: {w['english_by_name_and_place']:,}.", ""]
    return "\n".join(rows)


def add_to(path_json, path_md, section, version):
    """Put the section into a coverage/computed/<version>.json and its .md (replacing an older one;
    a new pair holds only it)."""
    from ...coverage.report import dumps

    doc = (
        json.loads(path_json.read_text(encoding="utf-8")) if path_json.exists() else {"data_version": version}
    )
    doc[SECTION] = section
    path_json.write_text(dumps(doc), encoding="utf-8")
    md = path_md.read_text(encoding="utf-8") if path_md.exists() else ""
    head = md.split("\n## English names\n", 1)[0].rstrip("\n")
    path_md.write_text(head + "\n\n" + markdown(section), encoding="utf-8")
