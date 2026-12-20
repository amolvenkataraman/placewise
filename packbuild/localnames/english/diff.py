"""English names against a release (`python -m packbuild.localnames english-diff`): every feature
whose name with `languages=["en"]`, from packs carrying names tables, differs from the name a
release of stored names answered, each with the source of its new name and a class saying which
part of the naming policy it follows (docs/deviations.md, "English names in 0.3.0").

Classes, first that fits:

- `curated`: a row of placewise-data `datasets/names` (an override, admin1.json) or the worldview
  tables' default name (decision 0001 rules 2, 4 and 6);
- `cldr`: CLDR `en`, normalised (0001 rules 1 and 3);
- `gazetteer`: a national gazetteer's official name (Taiwan's MOI romanisations, Japan's MLIT N03);
- `naturalearth`: Natural Earth's English name (0001 rules 2b and 3);
- `pack`: the pack's own name, cleaned (invisible characters, Unicode normalisation);
- `fallback`: the English fallback, a romanisation (decisions 0056-0065);
- `local`: no English name: a local-language name answers (docs/naming.md, resolution order);
- `spelling`: Wikidata's or GeoNames' English name, the release's but for marks, case, apostrophes
  or punctuation;
- `english`: Wikidata's or GeoNames' English name for a feature the release named otherwise (in
  its local language mostly: Lisboa and Lisbon, Wien and Vienna).
"""

import re
import sys
import time
import unicodedata
from pathlib import Path

from ..candidates import write_gz

COLUMNS = ("pack", "layer", "id", "release", "now", "tag", "kind", "source", "class")
_VERSION = re.compile(r"-\d{4}\.\d+(\.\d+)?$")
NATIONAL = ("mlit-ksj-n03", "molit-legal-dong", "moi-place-name-romanization", "japanpost-ken-all-rome")
_LETTERS = str.maketrans(
    {"’": "'", "ʻ": "'", "ʼ": "'", "‘": "'", "ı": "i", "ø": "o", "đ": "d", "ł": "l", "æ": "ae", "ß": "ss"}
)


def fold(text):
    """The name without case, marks, apostrophes, punctuation or "St." for "Saint"."""
    s = unicodedata.normalize("NFKD", text.translate(_LETTERS))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = re.sub(r"\bst\b\.?", "saint", s).replace("&", "and")
    return " ".join(t for t in re.split(r"[\W_]+", s) if t)


def classify(old, new, tag, kind, source):
    """The class of a changed name (module docstring)."""
    if source in ("override", "worldview"):
        return "curated"
    if source == "cldr":
        return "cldr"
    if source in NATIONAL:
        return "gazetteer"
    if source.startswith("naturalearth"):
        return "naturalearth"
    if kind == "transliteration":
        return "fallback"
    if tag != "en" and not tag.startswith("en-"):
        return "local"
    if source.startswith("pack:") or source == "stored":
        return "pack"
    return "spelling" if fold(old) == fold(new) else "english"


def _layers(geo):
    """(pack name without version, layer name, layer key) of every layer of the location packs."""
    for pack in geo.layers.packs:
        if "-names" in pack.name:
            continue
        for name in pack.layers:
            yield _VERSION.sub("", pack.name), name, f"{pack.name}/{name}"


def names(geo, prefs, batch=20000):
    """{(pack, layer): {id: (name, tag, kind, source)}} of every layer with Places (`prefs` a
    placewise._core.NamePrefs, or None for the stored names)."""
    out = {}
    for pack, lname, key in _layers(geo):
        layer = geo.layers.layer(key)
        if "id" not in layer.fields:
            continue
        ids = geo.layers.column(key, "id")
        got, t = {}, time.time()
        try:
            for lo in range(0, len(ids), batch):
                spec = [(key, r, "", None) for r in range(lo, min(len(ids), lo + batch))]
                for (_, r, _, _), made in zip(spec, geo.layers.engine.places(spec, prefs), strict=True):
                    name, entries = made[1], made[11]
                    entry = next((e for e in entries if e[0] == name), (name, "", "", "stored"))
                    got[ids[r]] = (name, entry[1], entry[2], entry[3])
        except KeyError:  # a layer no step answers (time zones, country facts ...)
            continue
        out[(pack, lname)] = got
        print(f"{key}: {len(ids)} features, {time.time() - t:.0f} s", file=sys.stderr, flush=True)
    return out


def _geocoder(paths):
    from placewise.engine import Geocoder
    from placewise.model import Settings

    world_first = sorted(paths, key=lambda p: (not re.match(r"world-\d", p.name), p.name))
    return Geocoder(packs=world_first, settings=Settings())


def diff(release, now):
    """[row of COLUMNS] for every feature named differently, sorted; `release` the release's pack
    directories, `now` the packs with names tables (names packs may be among them)."""
    from placewise import _core

    old = names(_geocoder(release), None)
    new = names(_geocoder(now), _core.NamePrefs(["en"], []))
    rows = []
    for key in sorted(set(old) & set(new)):
        for fid, (was, *_) in old[key].items():
            got = new[key].get(fid)
            if got is None or got[0] == was:
                continue
            name, tag, kind, source = got
            rows.append((*key, fid, was, name, tag, kind, source, classify(was, name, tag, kind, source)))
    return sorted(rows)


def write(rows, path):
    with write_gz(path) as f:
        f.write("\t".join(COLUMNS) + "\n")
        for row in rows:
            f.write("\t".join(str(v).replace("\t", " ") for v in row) + "\n")


def summary(rows):
    """{class: {layer key: count}} of the rows."""
    out = {}
    for row in rows:
        layer = f"{row[0]}/{row[1]}"
        by = out.setdefault(row[-1], {})
        by[layer] = by.get(layer, 0) + 1
    return out


def packs_in(folder):
    """A release's pack directories, or a folder's .pw files."""
    folder = Path(folder)
    dirs = [p for p in folder.iterdir() if p.is_dir() and (p / "pack.json").is_file()]
    return dirs or sorted(folder.glob("*.pw"))
