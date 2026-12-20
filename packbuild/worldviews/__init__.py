"""The worldview dataset: per view, what placewise answers for contested places (placewise-data
`datasets/worldviews/` and `datasets/names/overrides.json`, CC BY 4.0; placewise-data#8, the data
of placewise#20).

    docs = load()                                       # {"areas": ..., "units": ..., ...}
    register = Register.load()                          # decisions/index.json: ids, view codes, pins
    problems = check(docs, register)                    # [] when valid
    problems = check(docs, register, PackIds.read(world_dir, water_dir))  # also against the packs

**Files** (placewise-data `datasets/worldviews/README.md` describes every field):

| Key | File | Keyed by |
|---|---|---|
| `areas` | `worldviews/areas.json` | Natural Earth's disputed areas, `ne:<NE_ID>` (`worldviews` layer) |
| `units` | `worldviews/units.json` | admin-0 units, `iso:XX` or `ne:XXX` (`countries` layer) |
| `subdivisions` | `worldviews/subdivisions.json` | admin-1 ids; `view_only`: units only a view has |
| `names` | `worldviews/names.json` | pack ids: areas, water bodies (`wikidata:Q...`) |
| `maritime` | `worldviews/maritime.json` | dispute slugs, with Marine Regions MRGIDs |
| `overrides` | `names/overrides.json` | a list of (id, lang) label overrides, and `excluded_aliases` |

An entry answers de facto (`holder`, `admin1`) and, under `views`, each view whose answer differs.
`admin1` absent is the admin-1 polygon under the point, `null` none. `ne` / `ne_holder` record
Natural Earth's code where an entry departs from Natural Earth's column.

**Checks** (`check`): structure; every view code is one of the decision register's
(`decisions/schema/Views.pkl`, through index.json's `view_codes`); every decision id is a record of
the register and that record pins the file citing it (`datasets`); sources resolve; the files agree
with each other (maritime views with their areas', a subdivision with its area, names' defaults
with the overrides, claimants include every answer). With the built packs (`PackIds`): every id is
one the packs carry, every view is one the world pack has, and each view's country agrees with
Natural Earth's column unless the entry records Natural Earth's code (`ne`, `ne_holder`).

**Tables** (`tables`): `compile_tables` turns the dataset into the worldview tables the engine
reads (docs/pack-format.md, "Worldview tables"): the converter (packbuild.pack3) writes them into
the world and world-water packs, `write_builtin` into the copy compiled into the engine
(crates/placewise-engine/data/worldviews.pw, `python -m packbuild.worldviews builtin`) for packs
without them.

Modules: this one (loading, the register, pack ids), `rules` (keys, id syntax, the checks every
entry makes), `validate` (`check`), `tables` (the compiled tables), `__main__` (the CLI).
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from .. import datasets
from .. import decisions as register_index

FOLDER = "worldviews"
SCHEMA = 1
FILES = {
    "areas": (FOLDER, "areas.json"),
    "units": (FOLDER, "units.json"),
    "subdivisions": (FOLDER, "subdivisions.json"),
    "names": (FOLDER, "names.json"),
    "maritime": (FOLDER, "maritime.json"),
    "overrides": ("names", "overrides.json"),
}
DE_FACTO = "de_facto"
# Natural Earth's "no unit" code in the ADM0_A3_XX columns
NE_NONE = "-99"


def path(key, root=None):
    """The file of dataset `key` under the datasets folder (`root`, default packbuild.datasets)."""
    folder, name = FILES[key]
    return Path(root or datasets.root()) / folder / name


def repo_path(key):
    """The file's path as the decision register pins it (`datasets/worldviews/areas.json`)."""
    folder, name = FILES[key]
    return f"datasets/{folder}/{name}"


def load(root=None):
    """{key: document} of every file (FILES), from the datasets folder `root`."""
    return {key: json.loads(path(key, root).read_text(encoding="utf-8")) for key in FILES}


@dataclass
class Register:
    """What the check needs of the decision register (placewise-data decisions/index.json): the
    record ids, the view codes, and per record the dataset files it pins."""

    ids: frozenset
    views: frozenset  # view codes without de_facto
    pins: dict = field(default_factory=dict)  # id -> frozenset of pinned dataset paths

    @classmethod
    def from_index(cls, doc):
        pins = {
            e["id"]: frozenset(d["ref"] for d in e["dependencies"] if d["kind"] == "dataset")
            for e in doc["decisions"]
        }
        views = frozenset(v for v in doc["view_codes"] if v != DE_FACTO)
        return cls(ids=frozenset(pins), views=views, pins=pins)

    @classmethod
    def load(cls, index_path=None):
        """The register at `index_path`, default packbuild.decisions.default_path()."""
        return cls.from_index(register_index.load(index_path or register_index.default_path()))

    @classmethod
    def beside(cls, root=None):
        """The register of the placewise-data checkout holding the datasets folder `root`."""
        return cls.load(Path(root or datasets.root()).parent / "decisions" / register_index.NAME)


@dataclass
class PackIds:
    """The ids the built packs carry, and Natural Earth's per-view columns, for the pack checks."""

    countries: dict  # pack country id (iso:XX, ne:XXX) -> its row: adm0_a3 and adm0_a3_<view>
    admin1: dict  # admin-1 id -> its country (alpha-2, '' for none)
    areas: dict  # ne:<NE_ID> -> its row: name, adm0_a3, adm0_a3_<view>
    views: frozenset  # the world pack's view codes (upper case)
    water: frozenset | None = None  # the world-water pack's marine and lake ids; None: not checked
    cities: frozenset = frozenset()  # the world pack's city ids (a label override may name one)
    by_a3: dict = field(init=False, repr=False)

    def __post_init__(self):
        self.by_a3 = {}
        for cid, row in self.countries.items():
            self.by_a3.setdefault(row["adm0_a3"], cid[4:] if cid.startswith("iso:") else cid)

    @classmethod
    def read(cls, world_dir, water_dir=None):
        """The ids of a built world pack and, optionally, a world-water pack."""
        from placewise.constants import water as water_const
        from placewise.packs import open_pack

        pack = open_pack(world_dir)

        def rows(layer, keep):
            t = pack[layer]
            cols = {f: list(t.column(f)) for f in t.fields if keep(f)}
            return [{f: cols[f][i] for f in cols} for i in range(len(cols["id"]))]

        ne_cols = lambda f: f in ("id", "name", "adm0_a3") or f.startswith("adm0_a3_")  # noqa: E731
        countries = {r["id"]: r for r in rows("countries", ne_cols)}
        areas = {r["id"]: r for r in rows("worldviews", ne_cols)}
        a = pack["admin1"]
        admin1 = dict(zip(a.column("id"), a.column("country"), strict=True))
        views = frozenset(
            f[len("adm0_a3_") :].upper() for f in pack["worldviews"].fields if f.startswith("adm0_a3_")
        )
        cities = frozenset(pack["cities"].column("id"))
        water = None
        if water_dir is not None:
            wpack = open_pack(water_dir)
            water = frozenset(
                i
                for layer in (water_const.MARINE, *water_const.LAKE_LAYERS)
                for i in wpack[layer].column("id")
            )
        return cls(countries=countries, admin1=admin1, areas=areas, views=views, water=water, cities=cities)

    def unit_of(self, adm0_a3):
        """The dataset's country code for a Natural Earth ADM0_A3 (`CN`, `ne:SOL`), None when the
        code is no unit of the countries layer (an indeterminate code)."""
        return self.by_a3.get(adm0_a3)

    def country_ids(self):
        """Every country code an answer may give: alpha-2 and ne:XXX, as the dataset writes them."""
        return {c[4:] if c.startswith("iso:") else c for c in self.countries}


# re-exported: the checks are part of the module's documented use
from .validate import check  # noqa: E402

__all__ = ["FILES", "PackIds", "Register", "check", "load", "path", "repo_path"]
