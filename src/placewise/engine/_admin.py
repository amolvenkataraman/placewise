"""Country and admin1 for every point at once, the worldview mapping and disputed areas.

- country: the containing polygon; outside every polygon, the nearest country within
  TERRITORIAL_KM (12 nmi; Natural Earth's 1:10m coast misses some coastal points), rule "offshore".
  The point's disputed area (the world pack's worldviews layer; offshore, the nearest one of the
  same country within TERRITORIAL_KM) and the polygon are then mapped through the worldview order.
- country, at borders and on islands Natural Earth draws coarsely: a country pack's state or
  province holding the point decides (placewise.engine._borders), outside disputed areas.
- admin1: the containing polygon if it belongs to that country, else the nearest of that country's
  admin1 features within TERRITORIAL_KM ("nearest" on land, "offshore" at sea); in a disputed area,
  the admin1 the view's table gives it (rule "worldview", placewise.constants.worldviews). Country
  packs may then correct it (placewise.engine.naming).
"""

import numpy as np

from placewise.constants import lookup as const
from placewise.constants import worldviews as wv_const
from placewise.model import Disputed
from placewise.packs import once

from ._borders import Borders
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

            from ._worldview import curated

            engine = _core.Engine([p._core.pack for p in layers.packs], curated())
        self._engine = engine
        self.countries = layers.layer(const.COUNTRIES)
        self.admin1 = layers.layer(const.ADMIN1)
        self._disputes = {}
        self._flags = {}

    @once
    def areas(self):
        """The disputed areas (the worldviews layer of the first pack that has one), or None."""
        pack = next((p for p in self.layers.packs if wv_const.WORLDVIEWS in p), None)
        return self.layers.layer(self.layers.add(pack, wv_const.WORLDVIEWS)) if pack is not None else None

    @once
    def borders(self):
        """The country packs' states and provinces (placewise.engine._borders); falsy without any."""
        return Borders(self.layers, self)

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
        """Per admin1 feature: in a unit that is nobody's country (constants.worldviews.DE_FACTO_UNITS),
        so never reported as it stands."""
        return self._admin1_tables["unanswered"]

    @once
    def admin1_row_of_id(self):
        """{admin1 id: row}, for country packs whose states carry the same ids ("iso:US-CA")."""
        return self._admin1_tables["row_of_id"]

    @once
    def _codes(self):
        vocab, claimants, own = self._engine.country_codes()
        width = len(claimants[0]) if claimants else 1
        return vocab, np.array(claimants, dtype=np.int64).reshape(len(claimants), width), own

    @property
    def codes(self):
        """Country codes as small integers, shared by the cities' country column and claimants."""
        return self._codes[0]

    @property
    def claimant_codes(self):
        """(countries, width) claimant code ints per polygon, padded with -1."""
        return self._codes[1]

    @property
    def country_code(self):
        """Code int of each countries row, -1 when unknown."""
        return self._codes[2]

    # -- the vectorised answer --------------------------------------------------------------------

    def answer(self, a, lat, lon, order):
        """Fill a["cidx", "cmode", "area", "aidx", "amode", "view", "applied", "foreign"]: "area" is
        the disputed area or -1, "applied" the order entry that decided each point's country."""
        lat = np.ascontiguousarray(lat, dtype=np.float64)
        lon = np.ascontiguousarray(lon, dtype=np.float64)
        cidx, cmode, area = self._engine.admin_places(lat, lon)
        a["cidx"], a["cmode"], a["area"] = cidx, np.array(cmode, dtype=object), area
        self.borders.answer(a, lat, lon)
        view, applied, aidx, amode, foreign = self._engine.admin_finish(
            lat, lon, list(order), a["cidx"], a["cmode"].tolist(), a["area"]
        )
        a["view"], a["applied"] = view, np.array(applied, dtype=object)
        a["aidx"], a["amode"], a["foreign"] = aidx, np.array(amode, dtype=object), foreign

    def allowed(self, a, pts):
        """(len(pts), width) country code ints a city may have for each point, -1 padded; a row of
        -1 only means the country is unknown and any city may serve."""
        if self.worldviews is None:
            return np.full((len(pts), 1), -1, dtype=np.int64)
        base = self.claimant_codes[a["cidx"][pts]]
        view, foreign = a["view"][pts], a["foreign"][pts]
        extra = np.column_stack(
            [
                np.where(view >= 0, self.country_code[np.maximum(view, 0)], -1),
                np.where(foreign >= 0, self.country_code[np.maximum(foreign, 0)], -1),
            ]
        )
        return np.concatenate([base, extra], axis=1)

    def undisputed(self, a):
        """Per point: on land where a country pack may name the country reported (after the
        worldview): no admin1 coded for another country under it (Crimea's iso:UA-43 in Russia)."""
        return (a["cidx"] >= 0) & (a["foreign"] < 0)

    def view_only(self, a, pts, rows, flags, view):
        """`rows` (features of a country pack's layer, per point of `pts`) with -1 where the
        feature is flagged in `flags` (a column: true for ground only `view` gives that country,
        such as the India pack's `india_view_only`) and the point's country wasn't decided by `view`."""
        if flags is None:
            return rows
        key = id(flags)
        if key not in self._flags or self._flags[key][0] is not flags:
            self._flags[key] = (flags, np.array([_truthy(v) for v in flags], dtype=bool))
        flagged = self._flags[key][1]
        hide = (rows >= 0) & flagged[np.maximum(rows, 0)] & (a["applied"][pts] != view)
        return np.where(hide, -1, rows)

    def iso2_of_view(self, a):
        """Per point, the ISO alpha-2 code of the country reported (after the worldview), or ""."""
        if self.worldviews is None:
            return np.full(len(a["view"]), "", dtype=object)
        iso2 = np.array([*self.worldviews.iso2, ""], dtype=object)
        return iso2[np.where(a["view"] >= 0, a["view"], len(iso2) - 1)]

    def disputed(self, a, i, locked):
        """Disputed for point i of the answer `a` (on land or in territorial waters), or None
        when it is in no disputed area and its admin1 is coded for its own country."""
        ci, area, ai, foreign = (int(a[k][i]) for k in ("cidx", "area", "aidx", "foreign"))
        applied = a["applied"][i]
        key = (ci, area, ai if foreign >= 0 else -1, applied, locked)
        if key in self._disputes:
            return self._disputes[key]
        name = self.layers.place(const.ADMIN1, ai).name if foreign >= 0 else ""
        found = self._engine.disputed(ci, area, foreign, applied, name)
        out = None
        if found is not None:
            name, claimants, by, views = found
            out = Disputed(
                name=name, claimants=tuple(claimants), administered_by=by, applied_view=applied,
                views=dict(views), locked=locked,
            )  # fmt: skip
        self._disputes[key] = out
        return out


def _truthy(value):
    """A pack column's flag: a non-zero number, or text other than "", "0", "false", "no"."""
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "no")
    return bool(value)
