"""python -m placewise.tools.reference [--check]: the reference tables the Rust core reads.

The compiled engine and search (crates/placewise-engine, `reference`) answer what a text names
and what a country is called from the same tables as this package (placewise.constants.countries
and the constants search reads), written to one JSON file the crate embeds:
crates/placewise-engine/data/reference.json. Every client (Python, the server, the CLI, the wasm
build) reads them there, so none needs them passed in.

Name maps are written as Python builds them (keys normalised by constants._keys.key, the last
name with a key winning where the module's dict says so), so the crate needs no rule of its own
for which name wins. `--check` exits 1 when the committed file differs from the tables
(tests/tools/test_reference.py runs the same comparison).
"""

import argparse
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "crates" / "placewise-engine" / "data" / "reference.json"


def tables():
    """Every table as plain JSON values."""
    from placewise.constants import location_text, names, parks, search
    from placewise.constants.countries import (
        CITY_ALIASES,
        COUNTRIES,
        METROS,
        SUBREGIONS,
        ambiguous,
        conventions,
        countries,
    )
    from placewise.constants.countries.city_aliases import COUNTRY_ALIASES

    return {
        "countries": [[c.alpha2, c.alpha3, c.numeric, c.name, list(c.aliases)] for c in COUNTRIES],
        "country_by_name": dict(countries.BY_NAME),
        "subregions": {
            cc: {
                "records": [_subregion(s) for s in table.SUBREGIONS],
                "by_name": dict(table.BY_NAME),
            }
            for cc, table in SUBREGIONS.items()
        },
        "metros": [
            {
                "id": m.id,
                "key": m.key,
                "name": m.name,
                "country": m.country,
                "admin1": list(m.admin1),
                "aliases": list(m.aliases),
                "city_aliases": [[k, v] for k, v in m.city_aliases.items()],
                "cities": [[k, v] for k, v in m.cities.items()],
            }
            for m in METROS
        ],
        "city_aliases": [
            [alias, a.city, a.admin1, a.country, a.metro.key if a.metro else None, a.kind, a.reads_as]
            for alias, a in CITY_ALIASES.items()
        ],
        "country_aliases": [[k, v] for k, v in COUNTRY_ALIASES.items()],
        "ambiguous_cities": [
            [name, [[c.country, c.admin1, c.admin1_name, c.weight] for c in cands]]
            for name, cands in ambiguous.AMBIGUOUS_CITIES.items()
        ],
        "name_clashes": [
            [name, c.admin1, c.admin1_country, c.country, list(c.country_cities)]
            for name, c in ambiguous.NAME_CLASHES.items()
        ],
        "alpha3_any_case": sorted(conventions.ALPHA3_ANY_CASE),
        "lowercase_short_forms": sorted(conventions.LOWERCASE_SHORT_FORMS),
        "state_codes_also_countries": sorted(conventions.STATE_CODES_ALSO_COUNTRIES),
        "and_names": list(location_text.AND_NAMES),
        "place_kinds": list(names.PLACE_KINDS),
        "kind_aliases": [[k, v] for k, v in search.KIND_ALIASES.items()],
        "generic_park_names": sorted(parks.GENERIC_NAMES),
    }


def _subregion(s):
    """A subregion record: code, name, aliases, and the fields its table adds (kind, fips ...)."""
    out = {"code": s.code, "name": s.name, "aliases": list(s.aliases)}
    for field in getattr(type(s), "__dataclass_fields__", {}):
        if field not in out:
            value = getattr(s, field)
            out[field] = list(value) if isinstance(value, tuple) else value
    return out


def render():
    return json.dumps(tables(), ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m placewise.tools.reference", description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit 1 if the committed file is stale")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        if not args.out.is_file() or args.out.read_text(encoding="utf-8") != text:
            print(f"{args.out} is stale: run python -m placewise.tools.reference", file=sys.stderr)
            return 1
        return 0
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out} ({len(text.encode()):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
