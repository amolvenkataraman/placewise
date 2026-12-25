"""`countries`: which official borders each country of the world could use, in the order of people
not yet served (countries.csv, the work list for the records).

It joins COD-AB's levels (the bucket's index and the unit counts read from its files),
geoBoundaries' metadata table, and the upstream each country's borders have in placewise-data
research/admin2-sources.md, under the licence rules of a record (record.REFUSED_UPSTREAM). What it
says of a level is a proposal: `check` and a reader decide.
"""

import csv
import json
import re
from collections import defaultdict

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA3

from ...admin2.candidates import COD_REFUSED
from ...coverage.grade import MUNICIPAL
from ..read import files
from ..record import REFUSED_UPSTREAM
from .levels import COD_UNSTATED, KNOWN, OFFICIAL_ELSEWHERE, REACHABLE, SERVED

COLUMNS = (
    "iso3", "country", "population", "population_unserved", "best_source", "town_level", "town_unit",
    "units", "level_candidates", "licence", "upstream", "date", "usable", "why", "shipped_admin2",
    "shipped_admin2_is_municipal", "record", "geoboundaries_levels", "host_needed",
)  # fmt: skip
CODAB, GB = "ocha-cod-ab", "geoboundaries"
_RESEARCH = re.compile(r"\| ([A-Z]{3}) \| ([^|]+) \| ([\d.]+) " + r"\| (.*?) " * 5 + r"\| (.*) \|")
_COUNT = re.compile(r"adm([1-4]) (\d+)")
_OPEN = re.compile(
    r"Creative Commons Attribution(?!.*(Share|Non|NoDeriv))|CC0|Public Domain|Open Government Licen|"
    r"Open Data Commons Attribution|Etalab|Data license Germany - Attribution",
    re.I,
)
_DOUBTFUL = re.compile(r"wikimedia|wikipedia|geoBoundaries|GADM|citypopulation", re.I)
PEOPLE_PER_TOWN = (3_000, 150_000)  # the mean of a level that could be towns


def rows(codab_schema, gb_csv, research_md, packs, records):
    """The table's rows (dicts of COLUMNS), most unserved people first."""
    people = _people(packs)
    codab = _codab(codab_schema)
    boundaries = _geoboundaries(gb_csv)
    research = _research(research_md)
    out = []
    for iso3, country in sorted(BY_ALPHA3.items()):
        row = dict.fromkeys(COLUMNS, "")
        row |= {"iso3": iso3, "country": country.name, "population": people.get(iso3, 0)}
        shipped = files.shipped(packs, country.alpha2)
        row["shipped_admin2"] = shipped or ""
        row["shipped_admin2_is_municipal"] = "yes" if country.alpha2 in MUNICIPAL else "no" if shipped else ""
        row["geoboundaries_levels"] = _gb_text(boundaries.get(iso3, {}))
        doc = records.get(iso3)
        row["record"] = doc["status"] if doc else ""
        _propose(row, codab.get(iso3, {}), boundaries.get(iso3, {}), research.get(iso3))
        if doc:
            _from_record(row, doc)
        served = country.alpha2 in MUNICIPAL or iso3 in SERVED
        row["population_unserved"] = 0 if served else row["population"]
        out.append(row)
    return sorted(out, key=lambda r: (-r["population_unserved"], -r["population"], r["iso3"]))


def write(path, table):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(table)


def _people(packs):
    from placewise.packs import open_pack

    layer = open_pack(files.pack_path(packs, "world"))["countries"]
    out = defaultdict(int)
    for iso3, n in zip(layer.column("iso3"), np.asarray(layer.column("population")).tolist(), strict=True):
        if n and n > 0:
            out[iso3] = max(out[iso3], int(n))
    return out


def _codab(path):
    out = defaultdict(dict)
    with open(path, encoding="utf-8") as f:
        for r in json.load(f):
            if r.get("rows"):
                out[r["iso3"]][r["level"]] = r["rows"]
    return out


def _geoboundaries(path):
    """{iso3: {"admin3": (units, licence, source)}} of the levels whose terms could do."""
    out = defaultdict(dict)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            licence = f"{r['boundaryLicense']} {r['licenseDetail']}".strip()
            if r["boundaryType"] in ("ADM0", "ADM1") or not _OPEN.search(licence):
                continue
            if REFUSED_UPSTREAM.search(r["boundarySource"] + " " + r["boundarySourceURL"]):
                continue
            doubt = _DOUBTFUL.search(r["boundarySource"] + " " + r["boundarySourceURL"])
            source = r["boundarySource"] + (" (doubtful provenance)" if doubt else "")
            out[r["boundaryISO"]]["admin" + r["boundaryType"][-1]] = (
                int(float(r["admUnitCount"] or 0)), licence, source, bool(doubt))  # fmt: skip
    return out


def _gb_text(levels):
    return "; ".join(
        f"{k} {n} [{licence}; {source}]" for k, (n, licence, source, _) in sorted(levels.items())
    )


def _research(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if m := _RESEARCH.match(line):
                iso3, _, _, source, licence, _, levels, date, notes = m.groups()
                upstream = notes.split("upstream: ")[-1].strip() if "upstream: " in notes else ""
                counts = {f"admin{a}": int(n) for a, n in _COUNT.findall(levels)}
                out[iso3] = {"source": source.strip("`* "), "licence": licence.strip(), "levels": counts,
                             "date": date.strip(), "upstream": upstream, "notes": notes}  # fmt: skip
    return out


def _propose(row, codab, boundaries, research):
    research = research or dict.fromkeys(("source", "licence", "date", "upstream"), "") | {"levels": {}}
    iso3, known = row["iso3"], KNOWN.get(row["iso3"])
    levels = {k: v for k, v in (codab or research["levels"]).items() if k != "admin1"}
    row["level_candidates"] = "; ".join(f"{k} {v}" for k, v in sorted(levels.items()))
    sizes = levels or {k: v[0] for k, v in boundaries.items()}
    level = known[0] if known else _guess(sizes, row["population"])
    row["town_level"], row["town_unit"] = level, known[1] if known else ("guess by size" if level else "")
    row["host_needed"] = OFFICIAL_ELSEWHERE.get(iso3, "")
    refused = f"COD-AB's upstream is {COD_REFUSED[iso3]}" if iso3 in COD_REFUSED else ""
    ships_codab = research["source"] == CODAB
    if iso3 in REACHABLE:
        source, units, licence, upstream, where = REACHABLE[iso3]
        row |= {"best_source": source, "units": units, "licence": licence, "upstream": upstream}
        row |= {"usable": "yes", "why": where}
    elif level in codab and not refused:
        row |= {"best_source": CODAB, "licence": "CC-BY-3.0-IGO", "units": codab[level]}
        upstream = research["upstream"] if ships_codab and iso3 not in COD_UNSTATED else ""
        row |= {"upstream": upstream or COD_UNSTATED.get(iso3, ""), "date": research["date"]}
        row["usable"] = "yes" if upstream else "check"
        row["why"] = "file reachable" if upstream else "file reachable, but its upstream is not stated"
    elif level == "admin2" and row["shipped_admin2"] and not (ships_codab and refused):
        row |= {"best_source": research["source"], "licence": research["licence"], "usable": "yes"}
        row |= {"upstream": research["upstream"], "date": research["date"], "units": levels.get(level, "")}
        row["why"] = f"the published pack {row['shipped_admin2']} holds it: mark its rows"
    elif level in boundaries:
        n, licence, source, _ = boundaries[level]
        row |= {"best_source": GB, "licence": licence, "upstream": source, "units": n, "usable": "check"}
        row["why"] = "geoBoundaries' file is reachable; confirm the publisher's own licence page"
    elif refused:
        row |= {"usable": "no", "why": refused, "upstream": research["upstream"]}
    elif level in levels:
        row |= {"best_source": CODAB, "licence": "CC-BY-3.0-IGO", "units": levels[level], "usable": "blocked"}
        row |= {"upstream": research["upstream"], "date": research["date"]}
        row["why"] = "COD-AB has this level, but not in the reachable copy"
        row["host_needed"] = row["host_needed"] or f"data.humdata.org (cod-ab-{iso3.lower()})"
    else:
        row["usable"] = "blocked" if row["host_needed"] else "no"
        some = levels or boundaries
        row["why"] = "no open official level that is a town" if some else "no open levels found"


def _guess(levels, people):
    """The finest level whose units have the people of a town, on average."""
    for level in sorted(levels, reverse=True):
        if levels[level] and PEOPLE_PER_TOWN[0] <= people / levels[level] <= PEOPLE_PER_TOWN[1]:
            return level
    return ""


def _from_record(row, doc):
    source = doc["layers"].get(doc["town"], {}).get("source", doc["source"])
    row |= {"best_source": source["id"], "licence": source["licence"], "upstream": source["upstream"]}
    row |= {"date": source["date"], "town_level": doc["town"], "why": doc["reasons"][0]}
    row["usable"] = "no" if doc["status"] == "refused" else "yes" if doc["town"] else "check"
