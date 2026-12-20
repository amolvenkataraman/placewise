"""Measurements for the planner before schema 3 is written (docs/pack-planning.md, "Input:
the measurements"): today's packs from a schema-2 index.json, split per country by the coverage report's
feature counts, plus the planned packs as PLACEHOLDERS until they are built or estimated.

- `measured`: a schema-3 pack's own sizes, when `--index` is an index-v3.json (packbuild.pack3);
- `derived`: a schema-2 pack's `.tar.xz` size times PW_FACTOR (a seekable `.pw` against its
  `.tar.xz`); a pack covering a list of countries is split among them by feature count.
- `placeholder`: a guess for data not built yet (world-admin, the China family, admin2 worldwide).
  Every such unit says so in `provenance` and `notes`.

Names: `--names` takes the measured names units (`python -m packbuild.localnames units`, one per
target location unit, language and country, each measured by writing its names-pack sections) and
replaces every names placeholder with them, so no names unit is a guess. Without it, the
placeholders below (`_names`) stand in, as before names tables were built.

Built units replace placeholders (`--measured`, lists of units in the measurements format, such as
packbuild.admin2.packs' `measurements-admin2.json`): a unit replaces the one with its id, and any
`admin2/<CC>` unit replaces every admin 2 placeholder (a country without a measured one has no
licensable source); `--drop` removes placeholders nothing will build (`mac`).
"""

import json
import re
from collections import Counter
from pathlib import Path

from .units import MEASUREMENTS_SCHEMA, unit_from_dict, unit_to_dict

PW_FACTOR = 1.41  # a prototype of world, ind and usa: 86.7 MB of .pw, 61.4 MB of .tar.xz
INFLATE_FACTOR = 2.3  # inflated against compressed .pw (docs/pack-format.md, "Installed form")
PLACEHOLDER = "placeholder"
# names: compressed and inflated bytes per entry (fid 8, tag 2, kind 1, source 1, text ~14)
NAME_BYTES, NAME_INSTALLED = 14, 28
# PLACEHOLDER share of a country's features with a name in each language, by tier
NAME_TIERS = (
    (0.5, ("ar", "de", "es", "fr", "it", "ja", "ko", "pt", "ru", "zh-Hans")),
    (
        0.15,
        (
            "bn",
            "ca",
            "cs",
            "el",
            "fa",
            "fi",
            "he",
            "hi",
            "hu",
            "id",
            "nl",
            "pl",
            "ro",
            "sv",
            "th",
            "tr",
            "uk",
            "ur",
            "vi",
            "zh-Hant",
        ),
    ),
    (
        0.02,
        (
            "af",
            "am",
            "az",
            "be",
            "bg",
            "bs",
            "cy",
            "da",
            "et",
            "eu",
            "ga",
            "gl",
            "gu",
            "hr",
            "hy",
            "is",
            "ka",
            "kk",
            "km",
            "kn",
            "ky",
            "lo",
            "lt",
            "lv",
            "mk",
            "ml",
            "mn",
            "mr",
            "ms",
            "mt",
            "my",
            "ne",
            "no",
            "pa",
            "ps",
            "si",
            "sk",
            "sl",
            "sq",
            "sr",
            "sw",
            "ta",
            "te",
            "tg",
            "tk",
            "tl",
            "uz",
            "yo",
            "zu",
            "ha",
            "ig",
            "xh",
            "so",
            "or",
        ),
    ),
)
COUNTRY_NAME_SHARE = 0.2  # PLACEHOLDER: of a country pack's features, named per language above
COUNTRY_LANGUAGES = {  # PLACEHOLDER: extra languages for a country pack's own features
    "ind": {lang: 0.3 for lang in ("hi", "ta", "te", "bn", "mr", "gu", "kn", "ml", "pa", "or", "ur")},
    "hkg": {"zh-Hans": 0.9},
    "mac": {"zh-Hans": 0.9, "pt": 0.5},
    "twn": {"zh-Hans": 0.9},
    "can": {"fr": 0.6},
}
# PLACEHOLDER planned location packs: (unit id, kind, family, region, compressed bytes, why)
PLANNED = (
    ("world-admin", "admin", "admin", "*", 4_500_000, "#16: under the 5 MB UC2 budget"),
    ("chn", "country", "", "CN", 14_000_000, "#24: prefectures and counties, no licensable source yet"),
    ("twn", "country", "", "TW", 4_000_000, "#24: counties and townships"),
    ("hkg", "country", "", "HK", 800_000, "#24: 18 districts"),
    ("mac", "country", "", "MO", 150_000, "#24: parishes"),
)
ADMIN2_PREFIX = "admin2/"
ADMIN2_PER_ADMIN1, ADMIN2_BYTES = 10, 6_000  # PLACEHOLDER: admin2 units per admin1, bytes each
ADMIN2_SKIP = frozenset(("US", "CA", "IN", "CN", "HK", "MO", "TW"))  # have or will have country packs
_WORLD_NAMED = ("countries", "admin1", "cities", "airports")


def estimate(index_path, coverage_path, names_path=None, version=None, measured=(), drop=()):
    index = json.loads(Path(index_path).read_text(encoding="utf-8"))
    coverage = json.loads(Path(coverage_path).read_text(encoding="utf-8"))
    counts = _counts(coverage)
    units = _current(index, counts, sorted(coverage.get("worldviews", {})))
    units += _planned(counts)
    built = [u for path in measured for u in json.loads(Path(path).read_text(encoding="utf-8"))]
    units = replace_placeholders(units, built, drop)
    location = [u for u in units if u["kind"] != "names"]
    if names_path:
        units += json.loads(Path(names_path).read_text(encoding="utf-8"))
    else:
        units += _names(location, counts)
    version = (
        version
        or index.get("version")  # index-v3.json: one version for the release being planned
        or coverage.get("data_version")  # may measure an earlier release
        or next(iter(index["packs"].values()))["version"]
    )
    parsed = [unit_from_dict(u) for u in units]  # validates every unit
    return {"schema": MEASUREMENTS_SCHEMA, "version": version, "units": [unit_to_dict(u) for u in parsed]}


def _counts(coverage):
    """pack -> layer -> country -> features, from the coverage report's per-country counts."""
    out = {}
    for key, layer in coverage["features"].items():
        pack, _, name = key.partition("/")
        attrs = layer.get("attributes") or {}
        per = next(iter(attrs.values()), {})
        # alpha-2 codes only: Natural Earth's own codes for unrecognised areas (CYN) are no region
        out.setdefault(pack, {})[name] = {c: v[0] for c, v in per.items() if re.fullmatch("[A-Z]{2}", c)}
        out[pack][name]["*"] = layer["features"]
    return out


def _current(index, counts, worldviews):
    units, split = [], {}
    for name, entry in sorted(index["packs"].items()):
        suffix = name.partition("-")[2]
        family = "" if entry["kind"] in ("base", "country") else suffix
        covers = entry.get("covers") or ["*"]
        measured = index.get("schema") == 3  # index-v3.json: the .pw sizes themselves
        size = entry["size_bytes"] if measured else round(entry["size_bytes"] * PW_FACTOR)
        common = {
            "kind": entry["kind"],
            "family": family,
            "provenance": "measured" if measured else "derived",
            "sources": entry.get("sources", []),
        }
        if measured and entry.get("fallback"):
            common["fallback"] = list(entry["fallback"])
        elif entry["kind"] == "country":
            common["fallback"] = ["world"]
        if name == "world":
            common["worldviews"] = worldviews
        layers = counts.get(name, {})
        if len(covers) == 1:
            features = sum(c.get("*", 0) for c in layers.values())
            units.append(
                {
                    "id": name,
                    "region": covers[0],
                    "bytes": size,
                    "installed_bytes": entry["installed_bytes"],
                    "features": features,
                    **common,
                }
            )
            continue
        per = Counter()
        for layer in layers.values():
            per.update({c: n for c, n in layer.items() if c in covers})
        total = sum(per.values())
        split[name] = sorted(per)
        for country in sorted(per):
            share = per[country] / total
            units.append(
                {
                    "id": f"{name}/{country}",
                    "region": country,
                    "bytes": max(1, round(size * share)),
                    "installed_bytes": max(1, round(entry["installed_bytes"] * share)),
                    "features": per[country],
                    "notes": f"{name} split by feature count",
                    **common,
                }
            )
    for unit in units:  # requires: pack names -> the units they became
        pack = unit["id"].split("/")[0]
        need = index["packs"][pack].get("requires", [])
        unit["requires"] = [r if r not in split else f"{r}/{unit['region']}" for r in need]
    return units


def _planned(counts):
    units = []
    for uid, kind, family, region, size, why in PLANNED:
        units.append(
            _placeholder(uid, kind, family, region, size, why, ["world"] if kind == "country" else [])
        )
    for country, n in sorted(counts["world"]["admin1"].items()):
        if country == "*" or country in ADMIN2_SKIP:
            continue
        size = max(20_000, n * ADMIN2_PER_ADMIN1 * ADMIN2_BYTES)
        units.append(
            _placeholder(f"admin2/{country}", "country", "", country, size, "#25: admin2", ["world"])
        )
    return units


def replace_placeholders(units, built, drop=()):
    """`units` with the placeholders `built` (measured units) replace, and those in `drop`, left out."""
    ids = {u["id"] for u in built}
    any_admin2 = any(i.startswith(ADMIN2_PREFIX) for i in ids)
    gone = set(drop) | ids

    def replaced(u):
        if u["id"] in gone:
            return True
        return any_admin2 and u.get("provenance") == PLACEHOLDER and u["id"].startswith(ADMIN2_PREFIX)

    return [u for u in units if not replaced(u)] + list(built)


def _placeholder(uid, kind, family, region, size, why, fallback):
    return {
        "id": uid,
        "kind": kind,
        "family": family,
        "region": region,
        "bytes": size,
        "installed_bytes": round(size * INFLATE_FACTOR),
        "fallback": fallback,
        "provenance": PLACEHOLDER,
        "notes": f"PLACEHOLDER: {why}",
    }


def _names(location, counts):
    """PLACEHOLDER names units: world's named layers per country in every tier's languages, and
    each country pack's features in its extra languages."""
    units = []
    world = Counter()
    for layer in _WORLD_NAMED:
        world.update({c: n for c, n in counts["world"][layer].items() if c != "*"})
    for share, langs in NAME_TIERS:
        for lang in langs:
            for country, n in sorted(world.items()):
                if entries := round(n * share):
                    units.append(
                        _name_unit("world", lang, country, entries, ["countries", "admin1", "cities"])
                    )
    for unit in location:
        if unit["kind"] != "country":
            continue
        uid, region = unit["id"], unit["region"]
        features = unit.get("features") or round(unit["bytes"] / 200)  # PLACEHOLDER: ~200 B a feature
        langs = dict.fromkeys(NAME_TIERS[0][1], COUNTRY_NAME_SHARE) | COUNTRY_LANGUAGES.get(
            uid.split("/")[0], {}
        )
        for lang, share in sorted(langs.items()):
            if entries := round(features * share * (0.1 if uid.startswith("admin2/") else 1)):
                units.append(_name_unit(uid, lang, region, entries, ["admin"]))
    return units


def _name_unit(target, lang, region, entries, layers):
    return {
        "id": f"names/{target}/{lang}/{region}",
        "kind": "names",
        "region": region,
        "language": lang,
        "target": target,
        "layers": layers,
        "features": entries,
        "bytes": entries * NAME_BYTES,
        "installed_bytes": entries * NAME_INSTALLED,
        "provenance": PLACEHOLDER,
        "notes": "PLACEHOLDER: names estimate by tier share, no names data measured yet",
    }
