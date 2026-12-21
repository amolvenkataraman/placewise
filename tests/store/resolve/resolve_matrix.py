"""The cross-client resolver matrix (#21): preference sets over resolve_kit's index, each with the
resolution placewise-store gives. Python (test_resolve_matrix.py), the Rust crate (resolver/tests.rs)
and npm's resolvePacks (web/core/test/resolve.test.mjs) all check resolve-matrix.json, so the three
clients agree case by case.

    uv run python tests/store/resolve/resolve_matrix.py   # rewrite resolve-matrix.json
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from resolve_kit import VERSION, index, pack

MATRIX = Path(__file__).with_name("resolve-matrix.json")

CHENNAI = [12.8, 80.0, 13.3, 80.4]
FIJI = [-19, 177, -16, -179]  # across the antimeridian
LANGUAGES = [["local"], ["local", "zh-Hans"], ["ta"], ["zh"], ["pt-BR", "en"], ["eo", "local"], []]
REGIONS = [[], ["*"], ["hk"], ["IN-TN"], ["US", "CN"], ["FR"], [CHENNAI], [FIJI], ["RU", [22, 113, 23, 115]]]
WORLDVIEWS = [["de_facto"], ["IN"], ["CN", "XX", "de_facto"]]
KINDS = [["base", "country"], ["admin"], ["country", "postal"], ["base", "country", "water"]]
OVERRIDES = [None, {"IN-TN": ["ta", "en"], "JP": ["ja"]}]
INSTALLED = [{}, {"world": VERSION, "hkg": "2026.11.1", "chn": "2026.11.1"}]

# refusals every client must give alike
ERRORS = [
    ("kit", {"regions": ["India"]}),
    ("kit", {"regions": [[10, 0, 5, 1]]}),
    ("kit", {"regions": [[1, 2, 3]]}),
    ("kit", {"languages": ["english please"]}),
    ("kit", {"kinds": ["names"]}),
    ("kit", {"region_languages": {"Tamil Nadu": ["ta"]}}),
    ("no-bbox", {"regions": [[0, 0, 1, 1]]}),
    ("mixed", {}),
    ("cycle", {"regions": ["FR"], "kinds": ["postal"]}),
]


def indexes():
    sa = {
        "rus-sa": pack("country", ["RU"], 17_000, [41, 19, 82, -169]),
        "world-sa": {**pack("country", ["HK", "MO"], 3_000, [22, 113, 23, 115]), "share_alike": True},
    }
    no_bbox = index()
    del no_bbox["packs"]["usa"]["bbox"]
    # the credits an index-v3.json carries since data 2026.12: the resolver passes over them
    record = {"title": "T", "url": "https://t.example", "licence": "CC-BY-4.0", "credit": "T, CC BY 4.0"}
    return {
        "kit": {**index(**sa), "sources": {"t": {**record, "notice": "Changes: some"}}},
        "no-bbox": no_bbox,
        # a pack of a later release than its index's: an earlier one is listed again, never a later
        "mixed": index(odd={**pack("country", ["FR"], 1), "version": "2027.02"}),
        "cycle": index(
            a=pack("postal", ["FR"], 1, requires=["b"]), b=pack("postal", ["FR"], 1, requires=["a"])
        ),
    }


def cases():
    """252 preference sets: every language list with every region list (7 x 9), each block of 63
    under one kinds list, the other dimensions turning over at their own periods; then the refusals."""
    out = []
    for i in range(252):
        prefs = {
            "languages": LANGUAGES[i % 7],
            "regions": REGIONS[i % 9],
            "worldviews": WORLDVIEWS[(i // 7) % 3],
            "kinds": KINDS[i // 63],
            "share_alike": bool((i // 21) % 2),
        }
        if overrides := OVERRIDES[(i // 9) % 2]:
            prefs["region_languages"] = overrides
        installed, allow_replace = INSTALLED[(i // 3) % 2], (i // 5) % 4 != 0
        out.append(
            {"index": "kit", "preferences": prefs, "installed": installed, "allow_replace": allow_replace}
        )
    out += [{"index": n, "preferences": p, "installed": {}, "allow_replace": True} for n, p in ERRORS]
    return out


def run(case, docs):
    """placewise-store's answer for a case, through placewise._core: the resolution, or the
    refusal as {"error", "mixed_version"}."""
    from placewise.store.resolve import MixedVersionError, ResolveError
    from placewise.store.resolve.resolve import resolve_json

    try:
        return json.loads(
            resolve_json(docs[case["index"]], case["preferences"], case["installed"], case["allow_replace"])
        )
    except ResolveError as e:
        return {"error": str(e), "mixed_version": isinstance(e, MixedVersionError)}


def build():
    docs = indexes()
    return {"indexes": docs, "cases": [{**c, "expected": run(c, docs)} for c in cases()]}


if __name__ == "__main__":
    MATRIX.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {MATRIX}")
