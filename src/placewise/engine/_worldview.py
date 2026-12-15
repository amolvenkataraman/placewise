"""Worldviews: which country each point is reported as, under an ordered list of views.

The rules run in the compiled engine (crates/placewise-engine, worldview.rs). Natural Earth's
default polygons are drawn de facto (who administers the ground). Its countries file carries, per
view XX, a column `adm0_a3_xx` naming the admin-0 unit that view groups each polygon into, and its
disputed-areas file (the world pack's `worldviews` layer) does the same for 99 areas drawn over the
countries (Aksai Chin, Crimea, Gilgit-Baltistan ...). A worldview order such as ("IN", "de_facto")
is read left to right, per point:

- "de_facto": the country polygon's own country;
- "disputed": no country, if the point is in a disputed area; otherwise the next entry;
- a view code: the unit the view puts the point's disputed area in, else the unit it puts the
  country polygon in; if neither column has a usable value ("-99", a code that is no unit in the
  layer, or no column for that view: a warning lists the views the pack has), the next entry.

If nothing decides, the polygon's own country. On top of Natural Earth, the curated tables in
placewise.constants.worldviews apply (`curated` passes them to the engine): units that are
nobody's country answer as the unit that holds them (Siachen Glacier: India), views that merge
units Natural Earth keeps apart (CN: Hong Kong and Macau), admin1 per view for disputed areas, and
per-view area names.

`disputed` is reported for points in a disputed area, not for a view's claim on a whole country
(one view puts all of mainland China in Taiwan), and not for areas held by
constants.worldviews.UNFLAGGED_HOLDERS. Packs without the worldviews layer fall back to whole
polygons: a polygon is disputed when the views disagree about it.
"""

import warnings
from functools import lru_cache

import numpy as np

from placewise.constants import lookup as const
from placewise.constants import worldviews as wv_const


def curated():
    """The curated tables of placewise.constants.worldviews, as the engine takes them (read when
    a Geocoder opens its packs)."""
    return {
        "de_facto_units": dict(wv_const.DE_FACTO_UNITS),
        "unflagged_holders": sorted(wv_const.UNFLAGGED_HOLDERS),
        "view_units": {k: dict(v) for k, v in wv_const.VIEW_UNITS.items()},
        "view_admin1": {k: dict(v) for k, v in wv_const.VIEW_ADMIN1.items()},
        "view_area_names": {k: dict(v) for k, v in wv_const.VIEW_AREA_NAMES.items()},
    }


class Worldviews:
    """The engine's worldviews over the countries layer: per countries row its claimant code
    (`code`), ISO alpha-2 (`iso2`) and claimant rows; the views the pack has; order spelling."""

    def __init__(self, engine, tables):
        self._engine = engine
        self.n = tables["n"]
        self.code = tables["code"]
        self.iso2 = tables["iso2"]
        self.names = tables["names"]
        self.claimant_rows = [tuple(r) for r in tables["claimant_rows"]]
        self.row_of_iso2 = tables["row_of_iso2"]
        self.row_of_adm0 = tables["row_of_adm0"]
        self.iso3_to_iso2 = tables["iso3_to_iso2"]
        self.available = tables["available"]
        self.de_facto_row = tables["de_facto_row"]
        self.has_areas = tables["has_areas"]
        self._warned = set()

    def normalise(self, order):
        """A worldview order as a tuple: "de_facto" / "disputed" as is, view codes upper-case, ISO
        alpha-3 codes turned into the alpha-2 their column is named by ("ind" -> "IN"). A view
        the pack has no column for warns once, naming the views it has, and is skipped."""
        if isinstance(order, str):
            order = (order,)
        out = []
        for entry in order:
            text = str(entry).strip()
            low = text.lower()
            if low in (const.DE_FACTO, const.DISPUTED):
                out.append(low)
            elif len(low) == 3 and low not in self.available and text.upper() in self.iso3_to_iso2:
                out.append(self.iso3_to_iso2[text.upper()])
            else:
                out.append(text.upper())
        if not out:
            raise ValueError("a worldview order needs at least one entry")
        for view in out:
            special = view in (const.DE_FACTO, const.DISPUTED)
            if not special and view.lower() not in self.available and view not in self._warned:
                self._warned.add(view)
                known = ", ".join([const.DE_FACTO, const.DISPUTED, *(v.upper() for v in self.available)])
                warnings.warn(
                    f"worldview {view!r} is not in this pack and is skipped; available: {known}",
                    UserWarning,
                    stacklevel=4,
                )
        return tuple(out)

    def answer(self, order, cidx, area):
        """Per point (country polygon cidx, disputed area or -1): (row reported, -1 for none;
        the order entry that decided, an object array)."""
        rows, applied = self._engine.worldview_answer(list(order), cidx, area)
        return rows, np.array(applied, dtype=object)

    @lru_cache(maxsize=32)  # noqa: B019 - one Worldviews per Geocoder, a handful of orders
    def resolve(self, order):
        """Per country polygon as a whole: (rows it is reported as, -1 for none,). For points far
        offshore, which are in no disputed area."""
        return (self._engine.resolve(list(order)),)
