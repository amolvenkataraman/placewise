"""placewise-data's coverage/computed/osm-sa-study.json and .md, and the candidate threshold rules.

**Gain** of OpenStreetMap at a level L in country C, over a baseline class B (`attr`: publishable
today; `attr+blocked`: also the publish-blocked attribution-only inputs, were they signed off):

    gain(C, L) = P(C, osm∪B : L) - P(C, B : L)

the share of C's people (GHS-POP) living where OpenStreetMap answers level L and the baseline does
not; P is packbuild.coverage.metrics' population share. The same with `:local` keys is the gain in
local-language names.

A **rule** ships `<alpha3>-sa` with level L when gain(C, L) >= its threshold, the people added are at
least its floor, and L passes the rule's quality check: where a national reference exists, the
boundary agreement by population (packbuild.osm.measure.agreement) is at least its `reference`;
elsewhere (no reference) OpenStreetMap's own coverage of L is at least its `complete`, and the pack
is marked unverified.
"""

import json
import re

from ..planner.place import Item, place
from ..planner.regions import default_tree, scope_name
from ..planner.units import Policy
from . import extract, levels, measure, study

# reference: boundary agreement by population, where a national reference exists;
# complete: OpenStreetMap's own population coverage of the level, where none does
RULES = {
    "strict": {"gain": 0.90, "people": 1_000_000, "reference": 0.90, "complete": 0.95},
    "moderate": {"gain": 0.50, "people": 250_000, "reference": 0.90, "complete": 0.90},
    "permissive": {"gain": 0.05, "people": 0, "reference": 0.80, "complete": 0.50},
}
LEVELS = (2, 3)


def gain(country, level, baseline="attr", language="*"):
    """(share, people) OpenStreetMap adds at admin `level` over `baseline` in a country doc."""
    s = country["shares"]
    union = "all" if baseline == "attr+blocked" else "attr+osm"
    with_osm = s[f"{union}:admin{level}:{language}"][0] or 0.0
    without = s[f"{baseline}:admin{level}:{language}"][0] or 0.0
    g = max(0.0, with_osm - without)
    return g, g * country["population"]


def quality(doc, code, level):
    """("reference", agreement) where a reference exists, else ("completeness", OSM's own share)."""
    for a in doc["agreement"]:
        if a["country"] == code and a["level"] == level:
            return "reference", a["population"]
    return "completeness", doc["countries"][code]["shares"][f"osm:admin{level}:*"][0]


def apply(doc, rule, baseline="attr"):
    """[{country, alpha3, levels, people, bytes, deflate, verified}] the rule ships."""
    out = []
    for code, c in doc["countries"].items():
        chosen, people, verified = [], 0.0, True
        for level in LEVELS:
            g, n = gain(c, level, baseline)
            if g < rule["gain"] or n < rule["people"]:
                continue
            kind, q = quality(doc, code, level)
            if q is None or q < rule["reference" if kind == "reference" else "complete"]:
                continue
            chosen.append(level)
            people = max(people, n)
            verified &= kind == "reference"
        if not chosen:
            continue
        alpha3 = study.BY_CODE[code].alpha3
        out.append({
            "country": code, "alpha3": alpha3, "pack": f"{alpha3}-sa", "levels": chosen,
            "people_added": round(people), "verified": verified, **sizes(doc, code, chosen),
        })  # fmt: skip
    return out


def sizes(doc, code, chosen):
    """{bytes, deflate} of a country's study-pack layers at the `chosen` levels, and of the layers
    that stand in for them (levels.FILL)."""
    layers = doc["sa_packs"].get(study.BY_CODE[code].alpha3, {}).get("layers", {})
    keep = {measure.osm_layer(code, level).partition("/")[2] for level in chosen}
    keep |= {f"level{osm}" for level, osm in levels.FILL.get(code, {}).items() if level in chosen}
    return {k: sum(layers.get(x, {}).get(k, 0) for x in keep) for k in ("bytes", "deflate")}


def assets(packs):
    """The release assets the rule's `-sa` data would take under packbuild.planner's pooling
    (location thresholds: a country of 2 MiB or more is a pack of its own, smaller ones pool along
    the M49 tree), as [pack names, each with its countries]."""
    items = [Item(p["country"], p["deflate"], p["country"], (p["country"],)) for p in packs]
    tree = default_tree()
    groups, _ = place(items, tree, Policy().location)
    out = []
    for group in groups:
        node = tree.lca(i.node for i in group)
        out.append({"pack": f"{scope_name(node)}-sa", "countries": [i.node for i in group],
                    "deflate": sum(i.bytes for i in group)})  # fmt: skip
    return out


def proposals(doc):
    """{rule name: {rule, baseline, packs, assets}} for every rule, over both baselines."""
    out = {}
    for baseline, suffix in (("attr", ""), ("attr+blocked", ", blocked signed off")):
        for name, rule in RULES.items():
            packs = apply(doc, rule, baseline)
            out[name + suffix] = {"rule": rule, "baseline": baseline, "packs": packs,
                                  "assets": assets(packs)}  # fmt: skip
    return out


# The maintainer's decision of 2026-12-16 (placewise-data#10; research/osm-sa-study.md "Decision"): the
# moderate rule over the attribution-only sources as they now stand (COD-AB's CHN, CUB, MAR and TJK
# signed off the same day, so `attr+blocked`), less the levels an attribution-only source is planned
# for that the study did not measure (Taiwan's townships and villages: NLSC, the twn pack), plus
# India's districts (its 56 newer districts, which India Post's directory lacks:
# research/ind-new-districts-profile.md, option (b)). packbuild.osm.sa.SHIP is this list.
DECISION = {
    "rule": "moderate",
    "baseline": "attr+blocked",
    "planned": {"TW": [2, 3]},
    "added": {"IN": [2]},
    "decided": "2026-12-16",
}


def decided(doc, decision=DECISION):
    """{country: [levels]} the decision ships, from the study's JSON."""
    out = {}
    for p in apply(doc, RULES[decision["rule"]], decision["baseline"]):
        kept = [lv for lv in p["levels"] if lv not in decision["planned"].get(p["country"], [])]
        if kept:
            out[p["country"]] = kept
    for code, lvs in decision["added"].items():
        out[code] = sorted(set(out.get(code, [])) | set(lvs))
    return dict(sorted(out.items()))


def decision_summary(doc):
    """The decision as the JSON records it: the rule, its exclusions and additions, the countries
    and levels, and the release assets as packbuild.planner would pool them (study sizes)."""
    ship = decided(doc)
    packs = [{"country": c, "levels": lv, **sizes(doc, c, lv)} for c, lv in ship.items()]
    return {**DECISION, "ship": ship, "countries": len(ship), "assets": assets(packs)}


def dumps(doc):
    """JSON with one line per share pair ([population, land])."""
    text = json.dumps(doc, indent=1, ensure_ascii=False)
    return re.sub(r"\[\n\s*([-0-9.e]+|null),\n\s*([-0-9.e]+|null)\n\s*\]", r"[\1, \2]", text) + "\n"


def _pct(v):
    return "-" if v is None else f"{100 * v:.1f}%"


def markdown(doc):
    """The generated summary beside the JSON."""
    lines = [
        "# OpenStreetMap study (placewise-data#10)",
        "",
        f"Generated by `{doc['generator']}` from `osm-sa-study.json`; do not edit. The analysis and the "
        "proposed rule are in `research/osm-sa-study.md`. Metrics: placewise's "
        "`packbuild/coverage/metrics.py`; classes and gains: `packbuild/osm/report.py`.",
        "",
        f"Cells: {doc['grid']['cells']:,} blocks of {doc['grid']['block']} x {doc['grid']['block']} km of "
        "GHS-POP 2020 land inside the study countries' bounding boxes. Population weights: "
        f"{doc['inputs']['population']['credit']}; changes: {doc['inputs']['population']['changes']}.",
        "",
        "## Population share answered, by source class (de facto)",
        "",
        "`attr`: attribution-only, publishable today; `blk`: plus publish-blocked attribution-only inputs; "
        "`osm`: OpenStreetMap alone; `+osm`: attr or osm. `local`: named in a local language.",
        "",
        "| Country | People (M) | admin2 attr | blk | osm | +osm | admin2 local attr | +osm "
        "| admin3 attr | osm | +osm | locality local attr | +osm |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for code, c in doc["countries"].items():

        def p(k, s=c["shares"]):
            return _pct(s[k][0])

        lines.append(
            f"| {code} | {c['population'] / 1e6:.1f} | {p('attr:admin2:*')} | {p('attr+blocked:admin2:*')} "
            f"| {p('osm:admin2:*')} | {p('attr+osm:admin2:*')} | {p('attr:admin2:local')} "
            f"| {p('attr+osm:admin2:local')} | {p('attr:admin3:*')} | {p('osm:admin3:*')} "
            f"| {p('attr+osm:admin3:*')} | {p('attr:locality:local')} | {p('attr+osm:locality:local')} |"
        )
    lines += ["", "## Each OpenStreetMap admin_level's population share (any name / local name)", "",
              "`sub`: any unit at admin_level 5 or deeper. Bold: the level `packbuild/osm/levels.py` maps to "
              "admin2 or admin3.", "",
              "| Country | " + " | ".join(map(str, (*extract.LEVELS, "sub"))) + " |",
              "|---|" + "---|" * (len(extract.LEVELS) + 1)]  # fmt: skip
    for code, c in doc["countries"].items():
        mapped = set(levels.LEVELS.get(code, {}).values())
        cells = []
        for lv in (*extract.LEVELS, "sub"):
            a, loc = c["osm_levels"].get(f"{lv}:*"), c["osm_levels"].get(f"{lv}:local")
            cell = "-" if a is None else f"{_pct(a[0])} / {_pct(loc[0] if loc else 0)}"
            cells.append(f"**{cell}**" if lv in mapped and a is not None else cell)
        lines.append(f"| {code} | " + " | ".join(cells) + " |")
    lines += ["", "## Boundary agreement with national references", "",
              "| Country | Level | Reference | Population | Where OSM answers | Land "
              "| Units ref / OSM / matched | Names equal / contained |",
              "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for a in doc["agreement"]:
        lines.append(
            f"| {a['country']} | admin{a['level']} | `{a['reference']}` | {_pct(a['population'])} "
            f"| {_pct(a['where_osm_answers']['population'])} | {_pct(a['area'])} "
            f"| {a['reference_units']:,} / {a['osm_units']:,} / {a['matched_units']:,} "
            f"| {_pct(a['matched_names_equal'])} / {_pct(a['matched_names_contained'])} |"
        )
    if "decision" in doc:
        d = doc["decision"]

        def lv(items):
            return ", ".join(f"{c} admin {'+'.join(map(str, v))}" for c, v in items.items())

        lines += ["", "## Decision", "",
                  f"The maintainer's decision of {d['decided']}: the **{d['rule']}** rule over "
                  f"`{d['baseline']}`, less the levels an attribution-only source is planned for "
                  f"({lv(d['planned'])}), plus {lv(d['added'])}: {d['countries']} countries, "
                  f"{len(d['assets'])} release assets at the study's sizes.", "",
                  "| Country | Levels |", "|---|---|"]  # fmt: skip
        lines += [f"| {c} | admin {'+'.join(map(str, v))} |" for c, v in d["ship"].items()]
    lines += ["", "## Candidate rules", ""]
    for name, p in doc["proposals"].items():
        packs = p["packs"]
        total = sum(x["deflate"] for x in packs)
        listed = ", ".join(
            f"`{x['pack']}` (admin{'+'.join(map(str, x['levels']))}{'' if x['verified'] else ', unverified'})"
            for x in packs
        )
        lines.append(
            f"- **{name}** (gain >= {_pct(p['rule']['gain'])}, people >= {p['rule']['people']:,}, "
            f"agreement >= {_pct(p['rule']['reference'])} or OSM's coverage >= "
            f"{_pct(p['rule']['complete'])}, over "
            f"`{p['baseline']}`): {len(packs)} countries, {total / 1e6:.1f} MB deflated: {listed or 'none'}. "
            f"Pooled as the planner would: {len(p['assets'])} assets "
            f"({', '.join(a['pack'] for a in p['assets']) or 'none'})."
        )
    return "\n".join(lines) + "\n"
