"""Writes web/sandbox/test/coverage-fixture.json: a coverage report trimmed to what
packbuild.coverage.grade reads (every country's population shares that grade uses, and the first
attribute's per-country counts of the layers it counts), with grade.py's answers for every
country, which web/sandbox/test/coverage.test.mjs checks src/coverage.ts against.

    uv run python web/sandbox/scripts/coverage_fixture.py ../placewise-data/coverage/computed/2026.11.1.json

tests/packbuild/test_coverage_sandbox.py re-derives `expected` from the trimmed report, so the
fixture can't drift from grade.py.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # the checkout, for packbuild

from packbuild.coverage import grade as grading

OUT = Path(__file__).resolve().parents[1] / "test" / "coverage-fixture.json"
SHARES = ("admin0:*", "admin1:*", "admin1:local", "admin2:*", "admin3:*", "locality:*", "metro:*", "region:*")


def layers():
    """Every pack layer grade.py counts features of."""
    out = (
        set(grading.OFFICIAL_ADMIN1) | set(grading.CITY_OUTLINES) | {v[0] for v in grading.MUNICIPAL.values()}
    )
    for rule in grading.RULES.values():
        if rule[0] == "features":
            out |= set(rule[1])
    return sorted(out)


def trim(doc):
    countries = {}
    for code, entry in doc["worldviews"]["de_facto"]["countries"].items():
        share = entry.get("population_share")
        countries[code] = (
            {"population_share": {k: share[k] for k in SHARES if k in share}} if share is not None else {}
        )
    features = {}
    for layer in layers():
        attributes = (doc.get("features", {}).get(layer) or {}).get("attributes") or {}
        if attributes:
            name, counts = next(iter(attributes.items()))
            features[layer] = {"attributes": {name: counts}}
    return {
        "data_version": doc.get("data_version"),
        "keys": {k: {} for k in doc.get("keys", {})},
        "worldviews": {"de_facto": {"countries": countries}},
        "features": features,
    }


def synthetic():
    """A small report reaching the rules 2026.11.1 doesn't: municipal admin 2 (level 3, with a share
    whose percentage rounds half to even), official boundaries with 0, 2 and 5 extras (4, 5, 6), extras
    below the greens (stripes), the city threshold's edge, and a country with no shares."""
    full = {"admin0:*": 1.0, "admin1:*": 1.0, "locality:*": 0.95}

    def counts(*codes):
        return {"attributes": {"name:en": {c: [3, 3, 1.0] for c in codes}}}

    countries = {
        "BR": {"population_share": {**full, "admin2:*": 0.745, "locality:*": 0.5}},
        "MX": {"population_share": {**full, "admin2:*": 0.6999}},
        "JP": {"population_share": {**full, "admin2:*": 0.725}},
        "US": {"population_share": {**full, "admin2:*": 0.95, "metro:*": 0.05, "region:*": 0.3}},
        "CA": {"population_share": {**full, "metro:*": 0.0499, "region:*": 0.05, "admin2:*": 0.9}},
        "IN": {"population_share": {**full, "admin2:*": 0.9, "locality:*": 0.9}},
        "FR": {"population_share": {**full, "admin2:*": 0.9, "metro:*": 0.2, "region:*": 0.1}},
        "DE": {
            "population_share": {
                **full,
                "locality:*": 0.125,
                "admin2:*": 0.95,
                "metro:*": 0.1,
                "region:*": 0.5,
            }
        },
        "NZ": {"population_share": {**full, "metro:*": 0.01}},
        "AQ": {},
        "XX": {"population_share": {"admin0:*": None}},
        "YY": {"population_share": {"admin0:*": 1.0, "admin1:*": 0.89}},
    }
    features = {
        "bra/admin2": counts("BR"),
        "jpn/admin2": counts("JP"),
        "usa/places": counts("US", "NZ"),
        "usa/states": counts("US"),
        "can/csd": counts("CA", "IN"),
        "can/provinces": counts("CA", "NZ"),
        "usa-zip/zcta": counts("US", "DE"),
        "usa-parks/parks_state": counts("US", "DE"),
        "can-parks/parks_local": {"attributes": {"name:en": {"CA": [], "US": [0, 0, 0.0]}}},
        "ind/cities": counts("IN"),
    }
    return {"worldviews": {"de_facto": {"countries": countries}}, "features": features}


def expected(report):
    return {
        code: [g.level, list(g.extras), g.hatch, g.why] for code, g in sorted(grading.grades(report).items())
    }


def main(path):
    report = trim(json.loads(Path(path).read_text(encoding="utf-8")))
    made = synthetic()
    fixture = {
        "report": report,
        "expected": expected(report),
        "synthetic": made,
        "synthetic_expected": expected(made),
    }
    OUT.write_text(
        json.dumps(fixture, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {OUT} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main(sys.argv[1])
