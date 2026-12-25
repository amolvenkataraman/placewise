"""What each pack layer covers: the coverage keys (layer, admin level, name language) it answers,
the feature attributes counted, and the references checked against.

A **coverage key** is (layer, level, language):

- layer: what a person gets named: `admin` (with its level: 0 country, 1 state or province, 2
  county or district, 3 municipality), `locality`, `postal`, `metro`, `region`, `park` ...;
- language: `*` (any feature, named or not), a BCP-47 tag (a feature with a name in that
  language), or `local` (a feature with a name in a local language of its place: a field tagged
  `local`, or one whose tag is in the local-use list placewise-data's language policy gives the
  feature's admin-1 or country, packbuild.coverage.compute). An official name in Canada counts in
  the place's local languages as well as in English (`Spec.one_name`,
  packbuild.languages.ONE_NAME_COUNTRIES).

A key is present at a cell when any pack layer mapped to it answers there: a polygon containing
the cell's centre, or a point within its reach (the distance the engine names it from). The table
is keyed by `<pack name>/<layer>`; a layer it doesn't list counts under its own name, as a polygon
layer measured on cells or a point layer counted by features only. Today's stored names are
English (`name`, tag `en`), with a few fields in other languages.
"""

from dataclasses import dataclass, field

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.constants import naming

ANY = "*"
LOCAL = "local"
EN = "en"


@dataclass(frozen=True)
class Spec:
    layer: str
    level: int | None = None  # admin level, for `admin` layers
    names: dict = field(default_factory=lambda: {"name": EN})  # name field -> language tag
    reach_km: float | str | None = None  # points: covered within this distance (km, or a field)
    one_name: bool = False  # `name` is local too in languages.ONE_NAME_COUNTRIES (official names)
    spatial: bool = True  # measured on cells (population, area); False: by features only


ADMIN, LOCALITY, POSTAL, METRO, REGION, PARK, WATER = (
    "admin",
    "locality",
    "postal",
    "metro",
    "region",
    "park",
    "water",
)

TABLE = {
    "world/countries": Spec(ADMIN, 0),
    "world/admin1": Spec(ADMIN, 1),  # the engine's answer: offshore and worldview rules included
    "usa/states": Spec(ADMIN, 1),
    "can/provinces": Spec(ADMIN, 1, names={"name": EN, "name_fr": "fr"}),
    "ind/states": Spec(ADMIN, 1),
    "usa/counties": Spec(ADMIN, 2),
    "can/cd": Spec(ADMIN, 2, one_name=True),
    "ind/districts": Spec(ADMIN, 2),
    "can/csd": Spec(ADMIN, 3, one_name=True),
    "world/cities": Spec(LOCALITY, one_name=True, reach_km=lookup_const.CITY_RADIUS_KM),
    "world-towns/towns": Spec(LOCALITY),
    "usa/places": Spec(LOCALITY),
    "ind/cities": Spec(LOCALITY, names={"name": EN, "local_name": LOCAL}),
    "can/populated_places": Spec(LOCALITY, one_name=True, spatial=False),
    "ind/neighbourhoods": Spec("sublocality", spatial=False),
    "usa/postal_cities": Spec("postal_city"),
    "usa-zip/zcta": Spec(POSTAL),
    "can/fsa": Spec(POSTAL),
    "ind/pincodes": Spec(POSTAL),
    "world-postal/postal": Spec(POSTAL, reach_km="reach_km"),
    "ind/post_offices": Spec(POSTAL, spatial=False),
    "usa/cbsa": Spec(METRO),
    "usa/csa": Spec(METRO),
    "can/cma": Spec(METRO, one_name=True),
    "usa/regions": Spec(REGION),
    "can/regions": Spec(REGION),
    "ind/regions": Spec(REGION),
    "world-parks/park_points": Spec(PARK, reach_km="radius_km"),
    # counted by features only: not places a point on land is named by (water waits for the EEZ
    # mask, packbuild.coverage.metrics.MASKS), or not areas at all
    "world/worldviews": Spec("disputed", spatial=False),
    "world/timezones": Spec("timezone", spatial=False),
    "usa/timezones": Spec("timezone", spatial=False),
    "world/airports": Spec("poi", spatial=False),
    "world-notable/notable": Spec("poi", spatial=False),
    "world/country_facts": Spec("facts", spatial=False),
    "world-water/marine": Spec(WATER, spatial=False),
    "world-water/lakes": Spec(WATER, spatial=False),
    "world-water/reservoirs": Spec(WATER, spatial=False),
    "world-water/rivers": Spec(WATER, spatial=False),
}
PARK_LAYERS = ("parks_national", "parks_state", "parks_regional", "parks_local")

# a feature only some worldviews show (India's view of PIN areas other countries administer)
VIEW_ONLY = {"india_view_only": "IN"}

# feature attributes counted besides names: the attribute -> fields, any of which non-empty has it
ATTRIBUTES = {
    "population": ("population",),
    "admin1": ("admin1", "state", "state_code", "province"),
    "admin2": ("district", "cduid"),
}


# layers any pack may have, by name: the admin 2 of #25 and the China family (packbuild.admin2.packs,
# packbuild.china), whatever pack the planner put them in, and Taiwan's villages; their names are
# `name` and `name_<BCP-47 tag with _>`
BY_NAME = {"admin2": 2, "admin3": 3, "villages": 3}
# the same for the metro areas and curated regions of any country (packbuild.metros)
REGION_LAYERS = {naming.METROS_LAYER: METRO, naming.REGIONS: REGION}

# keys of the borders the engine answers a state and a town from (packbuild.coverage.grade): the units
# of any country's `states` layer, and those marked as the municipality (packbuild.municipal)
OFFICIAL_STATE, OFFICIAL_TOWN = "official_state", "official_town"
# the key of the metro areas and regions no list names: outlines a model drew, the same way in every
# country. They are answers, but not data a country has, so `metro` and `region` leave them out
MODELLED = "modelled_"


def derived(layer):
    """Per feature: its outline was drawn from other data (`method` "derived")."""
    if naming.METHOD_FIELD not in layer.fields:
        return np.zeros(layer.count, dtype=bool)
    return np.asarray(layer.column(naming.METHOD_FIELD)) == naming.METHOD_DERIVED


def modelled(layer, spec):
    """Per feature of a metro or region layer, whether a model drew it (`derived`), or None where
    there is none: those count under MODELLED + the layer's key, the others under the key itself."""
    if spec.layer not in (METRO, REGION):
        return None
    drawn = derived(layer)
    return drawn if drawn.any() else None


def official(layer):
    """{key: per feature, whether it is an official border the engine answers it from} of a polygon
    layer. An outline drawn from other data (`method` "derived") never is."""
    if layer.kind != "polygon" or "country" not in layer.fields:
        return {}
    drawn = derived(layer)
    if layer.name == naming.STATES_LAYER:
        return {OFFICIAL_STATE: ~drawn}
    if naming.MUNICIPAL_FIELD in layer.fields:
        return {OFFICIAL_TOWN: (np.asarray(layer.column(naming.MUNICIPAL_FIELD)) == "1") & ~drawn}
    return {}


def tagged_names(layer):
    """{field: language} of a layer's `name_<tag>` columns (`name` is a copy of one of them: the
    English one where the source has it), else {"name": "en"}."""
    out = {f: f.removeprefix("name_").replace("_", "-") for f in layer.fields if f.startswith("name_")}
    return out or {"name": EN}


def spec(pack, layer):
    """The Spec of `<pack>/<layer>` (pack and layer names)."""
    found = TABLE.get(f"{pack}/{layer.name}")
    if found is not None:
        return found
    if layer.name == naming.STATES_LAYER and "country" in layer.fields:
        return Spec(ADMIN, 1, names=tagged_names(layer))
    if layer.name in BY_NAME and layer.kind == "polygon":
        return Spec(ADMIN, BY_NAME[layer.name], names=tagged_names(layer))
    if layer.name in PARK_LAYERS:
        return Spec(PARK)
    if layer.name in REGION_LAYERS and layer.kind == "polygon":
        return Spec(REGION_LAYERS[layer.name], names=tagged_names(layer))
    return Spec(layer.name, spatial=layer.kind == "polygon")


def filled(layer, field, positive=False):
    """Per feature: the field holds a value (a non-empty string, true, a number that isn't the
    null sentinel or NaN; with `positive`, above 0)."""
    kind = layer.fields[field]
    col = layer.column(field)
    if kind == "str":
        return np.array([bool(v) for v in col], dtype=bool)
    if kind == "bool":
        return np.asarray(col, dtype=bool)
    values = np.asarray(col, dtype=np.float64)
    ok = np.isfinite(values)
    null = layer.nulls.get(field)
    if null is not None:
        ok &= values != float(null)
    if positive:
        ok &= values > 0
    return ok


ORDER = (ADMIN, LOCALITY, "sublocality", POSTAL, "postal_city", METRO, REGION, PARK)


def key_order(key):
    """Sort order of (layer, level, language) keys: admin levels first, then by ORDER; any
    feature, English, other tags, local."""
    layer, level, language = key
    rank = ORDER.index(layer) if layer in ORDER else len(ORDER)
    lang = {ANY: 0, EN: 1, LOCAL: 3}.get(language, 2)
    return (rank, layer, -1 if level is None else level, lang, language)


def key_name(layer, level, language):
    """ "admin1:en", "locality:*", "postal:local": a key's name in the report."""
    head = f"{layer}{level}" if level is not None else layer
    return f"{head}:{language}"


@dataclass(frozen=True)
class Reference:
    """An independent answer to compare the packs' with, over the cells the reference answers.
    `subject` is "admin1" (the engine's world admin1, keyed "<ISO2>-<code>") or "country" (the
    country the engine reports); `layer` is the reference `<pack>/<layer>` and `key` gives, from a
    feature's row ({field: value}), the same kind of key, or None where the reference doesn't
    answer."""

    name: str
    subject: str
    layer: str
    key: object  # callable: row -> key or None
    country: str


# in the Census states layer, but ISO 3166-1 countries of their own (and Natural Earth's): left out
US_TERRITORIES = frozenset({"AS", "GU", "MP", "PR", "VI"})
# Natural Earth's admin1 codes that ISO 3166-2 has since replaced: compared under the current code
ADMIN1_RENAMED = {"IN-CT": "IN-CG", "IN-OR": "IN-OD", "IN-TG": "IN-TS", "IN-UT": "IN-UK"}


def _us_state(row):
    return None if row["usps"] in US_TERRITORIES else row["id"].removeprefix("iso:")


def _us(row):
    return None if row["usps"] in US_TERRITORIES else "US"


REFERENCES = (
    Reference("US states: Natural Earth admin1 vs Census states", "admin1", "usa/states", _us_state, "US"),
    Reference(
        "Canada provinces: Natural Earth admin1 vs StatCan", "admin1", "can/provinces",
        lambda row: f"CA-{row['code']}", "CA",
    ),
    Reference(
        "India states: Natural Earth admin1 vs PIN-area states", "admin1", "ind/states",
        lambda row: row["iso"], "IN",
    ),
    Reference("US border: Natural Earth countries vs Census states", "country", "usa/states", _us, "US"),
    Reference(
        "Canada border: Natural Earth countries vs StatCan provinces", "country", "can/provinces",
        lambda row: "CA", "CA",
    ),
    Reference(
        "India border: Natural Earth countries vs PIN-area states", "country", "ind/states",
        lambda row: "IN", "IN",
    ),
)  # fmt: skip


def admin1_key(feature_id):
    """The key of a world admin1 feature from its id ("iso:IN-OR" -> "IN-OD")."""
    code = feature_id.removeprefix("iso:")
    return ADMIN1_RENAMED.get(code, code)
