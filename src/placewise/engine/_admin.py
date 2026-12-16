"""Country and admin1 for every point at once, the worldview mapping and disputed areas.

- country: the containing polygon; outside every polygon, the nearest country within
  TERRITORIAL_KM (12 nmi; Natural Earth's 1:10m coast misses some coastal points), rule "offshore".
  The point's disputed area (the world pack's worldviews layer; offshore, the nearest one of the
  same country within TERRITORIAL_KM) and the polygon are then mapped through the worldview order.
- country, at borders and on islands Natural Earth draws coarsely: a country pack's state or
  province holding the point decides (crates/placewise-engine, borders.rs), outside disputed
  areas.
- admin1: the containing polygon if it belongs to that country, else the nearest of that country's
  admin1 features within TERRITORIAL_KM ("nearest" on land, "offshore" at sea); where the
  worldview tables have entries about the point, the admin1 the deciding entry gives it (rule
  "worldview"): an admin-1 row, a unit only the view has (Hong Kong under CN, `view_place`), or
  none, and the admin-1 polygon as the admin-2 where the entry demotes it. Country packs may then
  correct it (placewise.engine.naming).
"""

import dataclasses

import numpy as np

from placewise.constants import lookup as const
from placewise.constants import worldviews as wv_const
from placewise.model import Disputed, Place, PlaceKind
from placewise.packs import once

from ._worldview import Worldviews


class Admin:
    """Country, admin1 and the worldview of points, answered by the compiled engine
    (crates/placewise-engine, admin.rs), with the arrays the other steps read."""

    def __init__(self, layers, engine=None):
        """`engine`: the Geocoder's placewise._core.Engine over the same packs (default: one made
        here)."""
        self.layers = layers
        if engine is None:
            from placewise import _core

            engine = _core.Engine([p._core.pack for p in layers.packs])
        self._engine = engine
        self.countries = layers.layer(const.COUNTRIES)
        self.admin1 = layers.layer(const.ADMIN1)
        self._disputes = {}

    @once
    def areas(self):
        """The disputed areas (the worldviews layer of the first pack that has one), or None."""
        pack = next((p for p in self.layers.packs if wv_const.WORLDVIEWS in p), None)
        if pack is None:
            return None
        return self.layers.layer(self.layers.add(pack, wv_const.WORLDVIEWS, maker=_area))

    @once
    def worldviews(self):
        tables = self._engine.worldviews()
        return Worldviews(self._engine, tables) if tables is not None else None

    # -- per-feature tables -----------------------------------------------------------------------

    @once
    def _admin1_tables(self):
        return self._engine.admin1_tables()

    @once
    def admin1_country(self):
        """Per admin1 feature, the countries row of its unit (adm0_a3), or -1."""
        return self._admin1_tables["country"]

    @once
    def admin1_foreign(self):
        return self._admin1_tables["foreign"]

    @once
    def admin1_unanswered(self):
        """Per admin1 feature: in a unit the worldview tables answer de facto as another country
        or none (Siachen Glacier), so never reported as it stands."""
        return self._admin1_tables["unanswered"]

    @once
    def admin1_row_of_id(self):
        """{admin1 id: row}, for country packs whose states carry the same ids ("iso:US-CA")."""
        return self._admin1_tables["row_of_id"]

    # -- the vectorised answer --------------------------------------------------------------------

    def answer(self, a, lat, lon, order):
        """Fill a["cidx", "cmode", "area", "csrc", "aidx", "amode", "view", "applied", "foreign"]:
        "area" is the disputed area or -1, "csrc" per point the country pack's unit layer source
        where a unit decided the country (None when none did), "applied" the order entry that
        decided each point's country."""
        lat = np.ascontiguousarray(lat, dtype=np.float64)
        lon = np.ascontiguousarray(lon, dtype=np.float64)
        self.fill(a, self._engine.admin_answer(lat, lon, list(order)))

    @staticmethod
    def fill(a, answer):
        """Fill `a` from the engine's admin answer tuple (placewise._core.Engine.admin_answer)."""
        cidx, cmode, area, csrc, view, applied, aidx, amode, foreign = answer
        a["cidx"], a["cmode"], a["area"] = cidx, np.array(cmode, dtype=object), area
        a["csrc"] = None
        if any(csrc):
            a["csrc"] = np.array([f"{k}:{const.POLYGON}" if k else None for k in csrc], dtype=object)
        a["view"], a["applied"] = view, np.array(applied, dtype=object)
        a["aidx"], a["amode"], a["foreign"] = aidx, np.array(amode, dtype=object), foreign

    def iso2_of_view(self, a):
        """Per point, the ISO alpha-2 code of the country reported (after the worldview), or ""."""
        if self.worldviews is None:
            return np.full(len(a["view"]), "", dtype=object)
        iso2 = np.array([*self.worldviews.iso2, ""], dtype=object)
        return iso2[np.where(a["view"] >= 0, a["view"], len(iso2) - 1)]

    def disputed(self, ci, area, ai, foreign, applied, sub, locked):
        """The Disputed of a point on land or in territorial waters (countries row `ci`, disputed
        area, admin1 row `ai`, the foreign country its code names, the worldview entry `applied`,
        the admin1 row `sub` whose worldview entries decide or -1), or None when it is in no
        disputed area, in no admin1 the worldview tables flag and its admin1 is coded for its own
        country. Made once per distinct answer."""
        named = sub if sub >= 0 else (ai if foreign >= 0 else -1)
        key = (ci, area, named, applied, locked)
        if key in self._disputes:
            return self._disputes[key]
        name = self.layers.place(const.ADMIN1, named).name if named >= 0 else ""
        found = self._engine.disputed(ci, area, sub, foreign, applied, name)
        out = None
        if found is not None:
            name, claimants, by, views, names, decision = found
            out = Disputed(
                name=name, claimants=tuple(claimants), administered_by=by or None, applied_view=applied,
                views=dict(views), locked=locked, names=dict(names), decision=decision,
            )  # fmt: skip
        self._disputes[key] = out
        return out

    def view_place(self, key, row, make):
        """The Place the worldview makes of a layer row (crates/placewise-engine, naming::Make):
        "admin2" an admin-1 polygon a view demotes, "unit:<k>" the view-only admin-1 unit k of the
        worldview tables (Hong Kong under CN) on the row whose entries name it, "name:<k>" the row
        named by entry k of the tables' names (the Gulf of America under US)."""
        cache = self.layers.cache(f"{key}#{make}")
        if row in cache:
            return cache[row]
        self.areas  # noqa: B018 - registers the disputed areas' layer, a unit's Place may stand on
        base = self.layers.place(key, row)
        if make == "admin2":
            from .naming import _common

            out = _common.rekind(self.layers, key, row, PlaceKind.ADMIN2)
        elif make.startswith("unit:"):
            uid, name, country = self._engine.view_unit(int(make[5:]))
            codes = {"iso": uid[4:]} if uid.startswith("iso:") else {}
            if country.startswith("iso:"):
                codes["country"] = country[4:]
            out = Place(
                uid, name, PlaceKind.ADMIN1, point=base.point, bbox=base.bbox, codes=codes,
                source=wv_const.SOURCE,
            )  # fmt: skip
        elif make.startswith("name:"):
            name = self._engine.view_name(int(make[5:]))[0]
            aliases = tuple(a for a in (base.name, *base.aliases) if a != name)
            out = dataclasses.replace(base, name=name, aliases=aliases)
        else:
            raise ValueError(f"unknown Place make {make!r}")
        cache[row] = out
        return out


def _area(get, layer, i):
    """A disputed area's Place (the worldviews layer): what a view-only unit standing on it takes
    its box from."""
    return Place(
        get("id"), get("name") or get("id"), PlaceKind.REGION, bbox=layer.bbox(i), source=wv_const.SOURCE
    )
