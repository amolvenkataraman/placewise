"""The features names are gathered for: every named feature of the current packs, with its stable
id, its group (country, admin1, city ...), country, a point, the keys sources join on, and the name
the pack stores today (itself a candidate, from the pack's own source).

A feature's stable id is `<pack>/<layer>/<id>` with the pack's own id ("world/cities/geonames:2988507",
"world/countries/iso:FR"), the id schema 3 keeps (#10).

Keys (`Feature.keys`, {kind: value}):

- `gn`: GeoNames id ("2988507"), `qid`: Wikidata item ("Q90");
- `iso2`: ISO 3166-1 alpha-2 (countries with a code of their own), `adm0_a3`: Natural Earth's
  unit (countries), `iso2_sub`: ISO 3166-2 ("US-CA", admin1 of any pack);
- `iata`, `icao`: airport codes;
- `fips_county`: US county FIPS; `lgd_state`, `lgd_district`, `lgd_local`: India's LGD codes;
  `sgc`: Statistics Canada's code (packbuild.localnames.sources.wikidata.CODE_PROPERTIES names the Wikidata
  property of each; `sgc` has none yet, so StatCan's units link by name to the world's cities,
  packbuild.localnames.links.same_places).

Layers left out: postal codes, time zones, curated regions, country facts (a copy of the countries)
and Natural Earth's disputed areas (their names are the decision register's, #20).
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from placewise.packs import open_pack

from . import tags

COUNTRY, ADMIN1, ADMIN2, ADMIN3, CITY, TOWN, LOCALITY = (
    "country",
    "admin1",
    "admin2",
    "admin3",
    "city",
    "town",
    "locality",
)
AIRPORT, POI, PARK, WATER, METRO = "airport", "poi", "park", "water", "metro"
GROUPS = (COUNTRY, ADMIN1, ADMIN2, ADMIN3, CITY, TOWN, LOCALITY, METRO, AIRPORT, POI, PARK, WATER)


@dataclass(frozen=True)
class Spec:
    group: str
    tag: str  # the language of the pack's `name` ("und": unknown, or several)
    keys: tuple = ()  # (key kind, field, prefix to strip)
    country: str | None = None  # field holding the ISO alpha-2 country, else found by position
    extra: tuple = ()  # (field, tag or "script", kind): more stored names
    # (field, prefix): the first-level unit the pack states (ISO 3166-2 once prefixed), taken when
    # the feature's point lies in no unit of its country: a box's centre may lie in a river, at sea
    # or across a border (Montréal's subdivision's lies in no province). Only then: India's pack
    # states codes ISO 3166-2 has since changed (IN-OR for IN-OD)
    admin1: tuple | None = None


_ID = ("id",)
_US, _CA, _IN = ("state", "US-"), ("province", "CA-"), ("state_code", "")
LAYERS = {
    # the unit's own code from its id: Natural Earth's pseudo-units (`ne:CLP` Clipperton Island,
    # `ne:KAB` Baikonur, `ne:CSI` Coral Sea Islands ...) store their sovereign's in `iso2`, and
    # would take the sovereign's names (decision 0001 rule 2b: they keep Natural Earth's)
    "world/countries": Spec(COUNTRY, "en", (("iso2", "id", "iso:"), ("adm0_a3", "adm0_a3", "")), "iso2"),
    "world/admin1": Spec(
        ADMIN1, "en", (("iso2_sub", "id", "iso:"), ("gn", "geonames", "geonames:")), "country"
    ),
    "world/cities": Spec(CITY, "und", (("gn", "id", "geonames:"),), "country"),
    "world/airports": Spec(AIRPORT, "en", (("iata", "iata", ""), ("icao", "icao", "")), "country"),
    "world-towns/towns": Spec(TOWN, "und", (("gn", "geonames", "geonames:"),), "country"),
    "world-notable/notable": Spec(
        POI, "en", (("qid", "id", "wikidata:"), ("iata", "iata", ""), ("icao", "icao", "")), "country"
    ),
    "world-parks/park_points": Spec(PARK, "en", (("qid", "wikidata", ""),)),
    "world-water/marine": Spec(WATER, "en", (("qid", "wikidata", ""),)),
    "world-water/lakes": Spec(WATER, "en", (("qid", "wikidata", ""),)),
    "world-water/reservoirs": Spec(WATER, "en", (("qid", "wikidata", ""),)),
    "world-water/rivers": Spec(WATER, "en", (("qid", "wikidata", ""),)),
    "usa/states": Spec(ADMIN1, "en", (("iso2_sub", "id", "iso:"),)),
    "usa/counties": Spec(ADMIN2, "en", (("fips_county", "id", "census:"),), admin1=_US),
    "usa/places": Spec(LOCALITY, "en", admin1=_US),
    "usa/cbsa": Spec(METRO, "en"),
    "usa/csa": Spec(METRO, "en"),
    "can/provinces": Spec(ADMIN1, "en", (("sgc", "pruid", ""),), extra=(("name_fr", "fr", "official"),)),
    "can/cd": Spec(ADMIN2, "und", (("sgc", "id", "statcan:"),), admin1=_CA),
    "can/csd": Spec(ADMIN3, "und", (("sgc", "id", "statcan:"),), admin1=_CA),
    "can/cma": Spec(METRO, "und", admin1=_CA),
    "can/populated_places": Spec(LOCALITY, "und", admin1=_CA),
    "ind/states": Spec(ADMIN1, "en", (("iso2_sub", "iso", ""), ("lgd_state", "lgd", ""))),
    "ind/districts": Spec(ADMIN2, "en", (("lgd_district", "lgd", ""),), admin1=_IN),
    "ind/cities": Spec(
        CITY, "en", (("lgd_local", "lgd", ""),), extra=(("local_name", "script", "official"),), admin1=_IN
    ),
    "ind/neighbourhoods": Spec(LOCALITY, "en"),
}  # fmt: skip
PARK_PACKS = {"usa-parks": "en", "usa-parks-local": "en", "can-parks": "und", "eur-parks": "en"}
# packs built from national authorities' data (Census, StatCan, LGD, NPS/PAD-US, CPCAD): their
# names are the official ones
NATIONAL_PACKS = frozenset({"usa", "can", "ind", "usa-parks", "usa-parks-local", "can-parks"})
PARK_LAYERS = ("parks_national", "parks_state", "parks_regional", "parks_local")
SKIP = frozenset(
    {"world/worldviews", "world/timezones", "world/country_facts", "world-postal/postal", "usa/postal_cities",
     "usa/regions", "usa/timezones", "usa-zip/zcta", "can/fsa", "can/regions", "ind/pincodes",
     "ind/post_offices", "ind/regions"}
)  # fmt: skip

# India's local names come in the state's script: the language each script stands for there
INDIA_SCRIPTS = {
    "Taml": "ta", "Telu": "te", "Beng": "bn", "Gujr": "gu", "Knda": "kn", "Mlym": "ml", "Orya": "or",
    "Guru": "pa", "Arab": "ur", "Deva": "hi",
}  # fmt: skip
INDIA_DEVANAGARI = {"IN-MH": "mr", "IN-GA": "kok", "IN-NL": "hi"}  # Devanagari states not written in Hindi


@dataclass
class Features:
    """Column-wise: one entry per feature."""

    fid: list = field(default_factory=list)
    group: list = field(default_factory=list)
    layer: list = field(default_factory=list)  # "<pack>/<layer>"
    country: list = field(default_factory=list)  # ISO alpha-2, "" for none
    admin1: list = field(default_factory=list)  # ISO 3166-2 of the world admin1 it lies in, ""
    lat: list = field(default_factory=list)
    lon: list = field(default_factory=list)
    population: list = field(default_factory=list)  # 0 when unknown
    keys: list = field(default_factory=list)  # [{kind: value}]
    stored: list = field(default_factory=list)  # [[(tag, name, kind)]]: the pack's own names

    def __len__(self):
        return len(self.fid)

    def index(self):
        """{fid: row}."""
        return {f: i for i, f in enumerate(self.fid)}


def _spec(pack, layer):
    key = f"{pack}/{layer}"
    if key in SKIP:
        return None
    if key in LAYERS:
        return LAYERS[key]
    if pack in PARK_PACKS and layer in PARK_LAYERS:
        return Spec(PARK, PARK_PACKS[pack])
    return None


def load(pack_dirs):
    """Features of every named layer of the packs at `pack_dirs`."""
    packs = {p.name: p for p in (open_pack(Path(d)) for d in pack_dirs)}
    world = packs.get("world")
    if world is None:
        raise ValueError("the world pack is needed (countries and admin1 place every feature)")
    countries, admin1 = world.layers["countries"], world.layers["admin1"]
    iso_of_country = np.array([v or "" for v in countries.column("iso2")], dtype=object)
    iso_of_admin1 = np.array(
        [i.removeprefix("iso:") if i.startswith("iso:") else "" for i in admin1.column("id")], dtype=object
    )
    out = Features()
    for pname in sorted(packs):
        pack = packs[pname]
        for lname, layer in pack.layers.items():
            spec = _spec(pname, lname)
            if spec is None:
                continue
            _add_layer(out, pname, lname, layer, spec, countries, admin1, iso_of_country, iso_of_admin1)
    return out


def _points(layer):
    """(lat, lon) arrays: a point layer's points, a polygon layer's bounding-box centres (an
    interior point for Census places, which store one)."""
    if layer.kind == "point":
        return np.asarray(layer.lat, dtype=np.float64), np.asarray(layer.lon, dtype=np.float64)
    if "intpt_lat" in layer.fields:
        return np.asarray(layer.column("intpt_lat"), dtype=np.float64), np.asarray(
            layer.column("intpt_lon"), dtype=np.float64
        )
    boxes = np.asarray(layer.bboxes(), dtype=np.float64)  # south, west, north, east
    lat = (boxes[:, 0] + boxes[:, 2]) / 2
    west, east = boxes[:, 1], boxes[:, 3]
    lon = np.where(west <= east, (west + east) / 2, ((west + east + 360) / 2 + 180) % 360 - 180)
    return lat, lon


def _str_column(layer, name):
    if name not in layer.fields:
        return None
    return [v if isinstance(v, str) and v else None for v in layer.column(name)]


def _add_layer(out, pname, lname, layer, spec, countries, admin1, iso_of_country, iso_of_admin1):
    n = len(layer)
    if not n:
        return
    ids = list(layer.column("id"))
    names = _str_column(layer, "name") or [None] * n
    lat, lon = _points(layer)
    in_country = countries.query(lat, lon)
    in_admin1 = admin1.query(lat, lon)
    found_country = np.where(in_country >= 0, iso_of_country[np.maximum(in_country, 0)], "")
    found_admin1 = np.where(in_admin1 >= 0, iso_of_admin1[np.maximum(in_admin1, 0)], "")
    stated = _str_column(layer, spec.country) if spec.country else None
    pop = layer.column("population") if "population" in layer.fields else None
    key_cols = [(kind, _str_column(layer, fld), prefix) for kind, fld, prefix in spec.keys]
    extra_cols = [(_str_column(layer, fld), tag, kind) for fld, tag, kind in spec.extra]
    state_codes = _str_column(layer, "state_code")
    stated_admin1 = _str_column(layer, spec.admin1[0]) if spec.admin1 else None
    for i in range(n):
        fid = f"{pname}/{lname}/{ids[i]}"
        country = (stated[i] if stated and stated[i] else found_country[i]) or ""
        if pname in ("usa", "usa-parks", "usa-parks-local", "usa-zip"):
            country = "US" if not country or country == "US" else country
        elif pname in ("can", "can-parks"):
            country = country or "CA"
        elif pname == "ind":
            country = "IN"
        keys = {}
        for kind, col, prefix in key_cols:
            if col is not None and col[i]:
                value = col[i]
                if prefix:
                    if not value.startswith(prefix):
                        continue
                    value = value[len(prefix) :]
                keys[kind] = value
        stored = []
        if names[i]:
            stored.append((spec.tag, names[i], "official" if pname in NATIONAL_PACKS else "local"))
        for col, tag, kind in extra_cols:
            if col is None or not col[i] or col[i] == names[i]:
                continue
            if tag == "script":
                script = tags.detect_script(col[i])
                if script == "Latn" or not script:
                    continue
                lang = INDIA_SCRIPTS.get(script)
                if script == "Deva" and state_codes:
                    lang = INDIA_DEVANAGARI.get(state_codes[i], lang)
                tag = lang or "und"
            stored.append((tag, col[i], kind))
        out.fid.append(fid)
        out.group.append(spec.group)
        out.layer.append(f"{pname}/{lname}")
        out.country.append(country)
        found = found_admin1[i] if found_admin1[i].startswith(f"{country}-") else ""
        if not found and stated_admin1 and stated_admin1[i]:
            found = f"{spec.admin1[1]}{stated_admin1[i]}"
        out.admin1.append(found or found_admin1[i] or (keys.get("iso2_sub") if spec.group == ADMIN1 else ""))
        out.lat.append(float(lat[i]))
        out.lon.append(float(lon[i]))
        p = int(pop[i]) if pop is not None else 0
        out.population.append(max(p, 0) if p < 2**62 else 0)
        out.keys.append(keys)
        out.stored.append(stored)
