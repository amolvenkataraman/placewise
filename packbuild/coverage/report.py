"""The coverage report: `coverage/computed/<data version>.json` (every number), a generated Markdown
summary beside it, and the seed of the by-hand matrix `coverage/manual.csv` (placewise-data).

Shares are rounded to 6 decimals, people and km² to whole numbers. In the JSON, a country is its
ISO 3166-1 alpha-2 code where it has one (else Natural Earth's unit code), and "-" holds the cells
no country claims. Worldviews other than de facto list only the countries whose numbers differ
(null: the view gives the country no cell).
"""

import csv
import io
import json

from placewise.constants.countries.countries import BY_ALPHA2

from . import layers
from .compute import DE_FACTO
from .metrics import EEZ, LAND, MASKS

SCHEMA = 1
NONE = "-"
SEEDED = "seeded, unreviewed"
GOOD = 0.9  # a seeded status is good from this population share up (manual.csv)
MANUAL_FIELDS = (
    "country",
    "name",
    "layer",
    "level",
    "language",
    "worldview",
    "status",
    "source",
    "notes",
    "review",
)
MANUAL_LAYERS = (("admin", 0), ("admin", 1), ("admin", 2), ("admin", 3), ("locality", None), ("postal", None))
MANUAL_LANGUAGES = (layers.EN, layers.LOCAL)
DEFINITIONS = {
    "population_share": "sum of p_i x_ik / sum of p_i over the country's cells (people, GHS-POP 2020)",
    "area_share": "sum of a_i x_ik / sum of a_i over the country's cells in the mask (km²)",
    "features": "[features, features with the attribute, share] per country and layer",
    "references": "sum of w_i [packs = reference] / sum of w_i over cells the reference answers",
}


def _r(x, nd=6):
    return None if x is None else round(float(x), nd)


def document(cov, data_version, inputs, block, generator, computed=None):
    """The report as a JSON-ready dict (see the module docstring); `computed` is the run's ISO date."""
    keys = [layers.key_name(*k) for k in cov.keys]
    views = {}
    base = None
    for view in cov.views:
        countries = _countries(cov, view, keys)
        if view == DE_FACTO:
            base = countries
            views[view] = {"world": _world(cov, view, keys), "countries": countries}
        else:
            changed = {c: v for c, v in countries.items() if not _same(v, base.get(c))}
            changed |= dict.fromkeys(sorted(set(base) - set(countries)))  # holds nothing in this view
            views[view] = {"countries": changed}
    pop_total, _ = cov.pop[DE_FACTO].world()
    area_total, _ = cov.area[DE_FACTO].world()
    return {
        "schema": SCHEMA,
        "data_version": data_version,
        "generator": generator,
        **({} if computed is None else {"computed": computed}),
        "packs": {p.name: p.version for p in cov.packs},
        "inputs": inputs,
        "grid": {
            "block": block,
            "cell_km2": block * block,
            "cells": cov.cells,
            "population": round(pop_total),
            "land_km2": round(area_total),
            # admin-0 units of the world pack no cell centre falls in: their shares are unmeasured
            "unmeasured": [c for c in cov.codes if c not in views[DE_FACTO]["countries"]],
        },
        "definitions": DEFINITIONS,
        "masks": {
            m: (why or "no maritime source yet: the EEZ shares wait for one") for m, why in MASKS.items()
        },
        "keys": {
            layers.key_name(*k): {"layer": k[0], "level": k[1], "language": k[2], "from": cov.key_from[k]}
            for k in cov.keys
        },
        "worldviews": views,
        "features": _features(cov),
        "references": _references(cov),
    }


def _same(a, b, tol=2e-6):
    """Whether two countries' figures agree: populations and areas within 1, shares within `tol`
    (a worldview's sums are de facto's with cells moved out and back, so they carry rounding)."""
    if a is None or b is None:
        return a is b
    if abs(a["population"] - b["population"]) > 1 or abs(a["land_km2"] - b["land_km2"]) > 1:
        return False
    pairs = [*zip(a["population_share"].values(), b["population_share"].values(), strict=True)]
    pairs += zip(a["area_share"][LAND].values(), b["area_share"][LAND].values(), strict=True)
    return all(x == y or (x is not None and y is not None and abs(x - y) <= tol) for x, y in pairs)


def _shares(sums, keys, g):
    total = sums.total[g]
    if total <= 0:
        return total, dict.fromkeys(keys)
    return total, {k: _r(sums.present[g, j] / total) for j, k in enumerate(keys)}


def _countries(cov, view, keys):
    out = {}
    for g, code in enumerate([*cov.codes, NONE]):
        pop, pshares = _shares(cov.pop[view], keys, g)
        area, ashares = _shares(cov.area[view], keys, g)
        if pop <= 0 and area <= 0:
            continue
        out[code] = {
            "population": round(pop),
            "land_km2": round(area),
            "population_share": pshares,
            "area_share": {LAND: ashares, EEZ: None},
        }
    return out


def _world(cov, view, keys):
    pop, ppresent = cov.pop[view].world()
    area, apresent = cov.area[view].world()
    return {
        "population": round(pop),
        "land_km2": round(area),
        "population_share": {k: _r(ppresent[j] / pop) if pop else None for j, k in enumerate(keys)},
        "area_share": {
            LAND: {k: _r(apresent[j] / area) if area else None for j, k in enumerate(keys)},
            EEZ: None,
        },
    }


def _features(cov):
    out = {}
    for name, entry in cov.feature_counts().items():
        out[name] = {
            "layer": entry["layer"],
            "level": entry["level"],
            "features": entry["features"],
            "attributes": {
                attr: {c or NONE: [n, k, _r(s)] for c, (n, k, s) in shares.items()}
                for attr, shares in entry["attributes"].items()
            },
        }
    return out


def _references(cov):
    out = []
    for r in cov.references:
        a = cov.agreement[r.name]
        shares = dict(zip(a.weights, a.shares()[0], strict=True))
        out.append({
            "name": r.name, "subject": r.subject, "reference": r.layer, "country": r.country,
            "population": _r(shares["population"]), "area": _r(shares["area"]),
            "cell_share": _r(shares["cells"]), "cells": int(a.answered[0, a.weights.index("cells")]),
        })  # fmt: skip
    return out


def dumps(doc):
    return json.dumps(doc, indent=1, ensure_ascii=False, sort_keys=False) + "\n"


# --- the Markdown summary ---


def _pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def gaps(doc, key, n=10):
    """The n countries with the most people `key` doesn't cover (de facto): [(code, people
    uncovered, population, share)]."""
    rows = []
    for code, c in doc["worldviews"][DE_FACTO]["countries"].items():
        s = c["population_share"].get(key)
        if code == NONE or s is None:
            continue
        uncovered = round(c["population"] * (1 - s))
        if uncovered > 0:
            rows.append((code, uncovered, c["population"], s))
    rows.sort(key=lambda r: (-r[1], r[0]))
    return rows[:n]


def _credits(doc):
    """The CC BY notice of each input the report was weighted with."""
    out = []
    for i in doc["inputs"].values():
        if i.get("credit"):
            out += [
                f"Weights: {i['credit']}. Source: {i['url']}. Licence: {i['licence']}, {i['licence_url']}. "
                f"Changes: {i['changes']}. Provided without warranty.",
                "",
            ]
    return out


def markdown(doc):
    """The generated summary of a report."""
    world = doc["worldviews"][DE_FACTO]["world"]
    g = doc["grid"]
    out = [
        f"# Coverage {doc['data_version']}",
        "",
        f"Generated by `{doc['generator']}` from `{doc['data_version']}.json`; do not edit. Metrics are "
        "defined in placewise's `packbuild/coverage/metrics.py`; none is the headline yet.",
        "",
        f"Cells: {g['cells']:,} blocks of {g['block']} x {g['block']} km of GHS-POP 2020 land, holding "
        f"{g['population']:,} people on {g['land_km2']:,} km². Packs: "
        + ", ".join(f"{n} {v}" for n, v in doc["packs"].items())
        + ".",
        "",
        *_credits(doc),
        "## World, by key (de facto)",
        "",
        "Share of the world's people, and of its land, where the packs answer the key at the cell's "
        "centre. `*`: any feature; `en`: one named in English; `local`: one named in a language of its "
        "place's local-use list (placewise-data's language policy: its admin-1's list, else its "
        "country's).",
        "",
        "| Key | Population | Land | From |",
        "|---|---|---|---|",
    ]
    for key, meta in doc["keys"].items():
        out.append(
            f"| `{key}` | {_pct(world['population_share'][key])} | {_pct(world['area_share'][LAND][key])} | "
            + ", ".join(meta["from"])
            + " |"
        )
    out += ["", "## Largest gaps (people not covered, de facto)", ""]
    for key in ("admin1:*", "admin2:*", "locality:*", "postal:*", "admin1:local"):
        if key not in doc["keys"]:
            continue
        rows = gaps(doc, key)
        out.append(
            f"`{key}`: " + "; ".join(f"{c} {p / 1e6:,.1f} M ({_pct(1 - s)})" for c, p, _, s in rows) + "."
        )
        out.append("")
    attrs = ["name:en", "name:local", "population", "admin1", "admin2"]
    out += [
        "## Features (world)",
        "",
        "Share of each layer's features with the attribute (`-`: the layer has no such field).",
        "",
        "| Layer | Features | " + " | ".join(attrs) + " |",
        "|---|---|" + "---|" * len(attrs),
    ]
    for name, f in doc["features"].items():
        cells = [_pct(f["attributes"][a]["*"][2]) if a in f["attributes"] else "-" for a in attrs]
        out.append(f"| `{name}` | {f['features']:,} | " + " | ".join(cells) + " |")
    out += [
        "",
        "## Reference agreement",
        "",
        "| Check | Population | Land | Cells |",
        "|---|---|---|---|",
    ]
    for r in doc["references"]:
        out.append(f"| {r['name']} | {_pct(r['population'])} | {_pct(r['area'])} | {_pct(r['cell_share'])} |")
    out += ["", "## Worldviews", "", "Countries whose numbers differ from de facto, per view:", ""]
    changed = {v: sorted(w["countries"]) for v, w in doc["worldviews"].items() if v != DE_FACTO}
    for view, codes in changed.items():
        out.append(f"- {view}: {', '.join(codes) or 'none'}")
    out += ["", f"Area over EEZ: {doc['masks'][EEZ]}.", ""]
    return "\n".join(out)


# --- the by-hand matrix ---


def manual_rows(doc, existing=()):
    """manual.csv's rows: every ISO 3166-1 country x MANUAL_LAYERS x MANUAL_LANGUAGES, de facto, plus
    a country row per worldview whose figures for it differ; status, source and notes seeded from
    the report. Rows already reviewed (review not "seeded, unreviewed") in `existing` are kept as
    they are."""
    kept = {_row_key(r): r for r in existing if r.get("review") != SEEDED}
    sources = _sources_by_country(doc)
    rows = []
    for alpha2 in sorted(BY_ALPHA2):
        country = BY_ALPHA2[alpha2]
        for layer, level in MANUAL_LAYERS:
            for language in MANUAL_LANGUAGES:
                rows.append(_seed(doc, sources, alpha2, country.name, layer, level, language, DE_FACTO))
        for view, w in doc["worldviews"].items():
            if view != DE_FACTO and alpha2 in w["countries"]:
                rows.append(_seed(doc, sources, alpha2, country.name, "admin", 0, layers.EN, view))
    return [kept.get(_row_key(r), r) for r in rows]


def _row_key(row):
    return tuple(str(row.get(f) or "") for f in ("country", "layer", "level", "language", "worldview"))


def _sources_by_country(doc):
    """{(key name, country): [pack layers with features there]}."""
    out = {}
    for key, meta in doc["keys"].items():
        for name in meta["from"]:
            attrs = doc["features"].get(name, {}).get("attributes", {})
            per = next(iter(attrs.values()), {})
            for code, (n, _, _) in per.items():
                if n and code != NONE:
                    out.setdefault((key, code), []).append(name)
    return out


def _seed(doc, sources, alpha2, name, layer, level, language, view):
    key = layers.key_name(layer, level, language)
    countries = doc["worldviews"][view]["countries"]
    erased = view != DE_FACTO and alpha2 in countries and countries[alpha2] is None
    entry = countries.get(alpha2) if view == DE_FACTO or alpha2 in countries else None
    if entry is None and view != DE_FACTO and not erased:
        entry = doc["worldviews"][DE_FACTO]["countries"].get(alpha2)
    p = entry["population_share"].get(key) if entry else None
    a = entry["area_share"][LAND].get(key) if entry else None
    from_ = sources.get((layers.key_name(layer, level, layers.ANY), alpha2), [])
    head = key.split(":")[0]
    if erased:
        status, why = "none", f"the {view} view reports none of its ground as this country"
    elif key not in doc["keys"] and not from_:
        status, why = "none", f"no {head} layer in the {doc['data_version']} packs"
    elif entry is None:
        status = "partial" if from_ else "none"
        if alpha2 in doc["grid"]["unmeasured"]:
            why = f"no {doc['grid']['block']} km cell centre falls in it; not measured on cells"
        else:
            why = "no admin-0 unit of its own in the world pack (Natural Earth counts it in another country)"
    else:
        s = p if entry["population"] > 0 else a
        status = "none" if not s else "good" if s >= GOOD else "partial"
        why = f"population {_pct(p)}, land {_pct(a)}"
        if not from_ and not s and language in (layers.ANY, layers.EN):
            why = f"no {head} source for it in the packs; {why}"
        if view != DE_FACTO:
            why += f"; in this view {entry['population']:,} people, {entry['land_km2']:,} km²"
    return {
        "country": alpha2, "name": name, "layer": layer, "level": "" if level is None else level,
        "language": language, "worldview": view, "status": status,
        "source": " ".join(sorted(from_)), "notes": f"{doc['data_version']} computed: {why}",
        "review": SEEDED,
    }  # fmt: skip


def read_manual(text):
    return list(csv.DictReader(io.StringIO(text)))


def write_manual(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=MANUAL_FIELDS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({f: r.get(f, "") for f in MANUAL_FIELDS})
    return buf.getvalue()


def headline(doc):
    """{key: (population share, land share)} of the world, de facto (for logs and the CLI)."""
    world = doc["worldviews"][DE_FACTO]["world"]
    return {k: (world["population_share"][k], world["area_share"][LAND][k]) for k in doc["keys"]}
