"""The dataset's Natural Earth labels against Natural Earth's own name fields.

`ne_name` in areas.json and units.json says which Natural Earth feature an entry is about, for a
person reading the file. A wrong label hides a wrong row: units.json once called `ne:PGA` "Wake
Island", copied from Natural Earth's NAME_EN, though PGA is the Spratly Islands (NAME "Spratly Is.",
NAME_LONG and ADMIN "Spratly Islands"); NAME_EN, filled from Wikidata, is wrong for that row.

The rule (`label_problems`):

- a unit's label is one of Natural Earth's English name fields for the unit (`PRIMARY`: NAME,
  NAME_LONG, ADMIN, GEOUNIT, SUBUNIT, BRK_NAME, FORMAL_EN, NAME_SORT, NAME_CIAWF), compared
  without case, accents, punctuation and spacing; or NAME_EN where NAME_EN itself shares a
  distinctive word (not "island", "bank", "the" ...) with NAME, NAME_LONG or ADMIN, so a NAME_EN
  naming another place is never accepted;
- an area's label is its BRK_NAME, with the byte-order marks and the spellings the world pack's
  build corrects (placewise.constants.worldviews.AREA_NAMES).

`NaturalEarth.read(countries_shp, disputed_shp)` reads the two shapefiles; `from_archive()` finds
them in the raw archive ($PACKBUILD_ARCHIVE, the copies sources.lock.json pins).
"""

import re
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

PRIMARY = (
    *("NAME", "NAME_LONG", "ADMIN", "GEOUNIT", "SUBUNIT"),
    *("BRK_NAME", "FORMAL_EN", "NAME_SORT", "NAME_CIAWF"),
)
SHOWN = ("NAME", "NAME_LONG", "ADMIN", "NAME_EN")  # what a problem quotes
# words too common in feature names to tie a NAME_EN to its row
GENERIC = frozenset(
    {
        *("the", "of", "and", "in", "de", "la", "le", "el", "is", "isl", "island", "islands", "isle"),
        *("bank", "banks", "reef", "reefs", "shoal", "atoll", "zone", "area", "base", "naval"),
        *("glacier", "field", "territory", "republic", "state", "states", "rocks"),
    }
)
COUNTRIES = ("naturalearth", "countries", "countries/ne_10m_admin_0_countries.zip")
DISPUTED = ("naturalearth", "disputed_areas", "disputed_areas/ne_10m_admin_0_disputed_areas.zip")


def _norm(text):
    text = unicodedata.normalize("NFKD", str(text or "").lstrip("\ufeff"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z]+", " ", text.casefold()).strip()


def _words(text):
    return {w for w in _norm(text).split() if w not in GENERIC and len(w) > 1}


@dataclass
class NaturalEarth:
    """Natural Earth's attributes by the dataset's ids: units ({"iso:XX" | "ne:XXX": properties},
    the world pack's countries ids) and areas ({"ne:<NE_ID>": properties})."""

    units: dict
    areas: dict

    @classmethod
    def read(cls, countries_shp, disputed_shp):
        from placewise.io import read_shapefile

        from ..sources import naturalearth

        props = [f.properties for f in read_shapefile(countries_shp)]
        ids = naturalearth.countries(countries_shp).columns["id"]
        units = dict(zip(ids, props, strict=True))
        disputed = [f.properties for f in read_shapefile(disputed_shp)]
        areas = {f"ne:{int(p.get('NE_ID') or 0)}": p for p in disputed}
        return cls(units=units, areas=areas)

    @classmethod
    def from_archive(cls, archive_root=None):
        """The archived Natural Earth files (the lockfile's copies), or None when the archive is
        off ($PACKBUILD_ARCHIVE unset) or lacks them."""
        from .. import archive

        root = archive_root or archive.root()
        if root is None:
            return None
        found = []
        for source, download, file in (COUNTRIES, DISPUTED):
            path = archive.find(root, archive.Located(source, download, file))
            if path is None:
                return None
            found.append(path)
        with tempfile.TemporaryDirectory() as tmp:
            shps = []
            for k, path in enumerate(found):
                dest = Path(tmp) / str(k)
                with zipfile.ZipFile(path) as z:
                    z.extractall(dest)
                shps.append(next(dest.glob("*.shp")))
            return cls.read(*shps)


def unit_label_ok(label, props):
    want = _norm(label)
    if any(want == _norm(props.get(f)) for f in PRIMARY if props.get(f)):
        return True
    en = props.get("NAME_EN")
    if not en or want != _norm(en):
        return False
    own = set().union(*(_words(props.get(f)) for f in ("NAME", "NAME_LONG", "ADMIN")))
    return bool(_words(en) & own)


def area_label_ok(label, props):
    from placewise.constants.worldviews import AREA_NAMES

    brk = str(props.get("BRK_NAME") or "").strip(" \x00").lstrip("\ufeff")
    return _norm(label) in {_norm(brk), _norm(AREA_NAMES.get(brk, brk))}


def _quote(props, fields):
    return ", ".join(f"{f} {str(props.get(f)).strip()!r}" for f in fields if props.get(f))


def label_problems(docs, ne):
    """Every `ne_name` of areas.json and units.json that is not Natural Earth's name of its row."""
    out = []
    for uid, e in docs["units"]["units"].items():
        props = ne.units.get(uid)
        label = e.get("ne_name")
        if props is None:
            out.append(f"units.json {uid}: no unit of Natural Earth's countries file has this id")
        elif not unit_label_ok(label, props):
            out.append(f"units.json {uid}: ne_name {label!r} is not Natural Earth's ({_quote(props, SHOWN)})")
    for aid, e in docs["areas"]["areas"].items():
        props = ne.areas.get(aid)
        label = e.get("ne_name")
        if props is None:
            out.append(f"areas.json {aid}: no area of Natural Earth's disputed areas has this NE_ID")
        elif not area_label_ok(label, props):
            brk = _quote(props, ("BRK_NAME",))
            out.append(f"areas.json {aid}: ne_name {label!r} is not Natural Earth's ({brk})")
    return out
