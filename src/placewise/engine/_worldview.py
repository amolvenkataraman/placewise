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

If nothing decides, the polygon's own country.

What each view answers comes from the worldview tables (crates/placewise-engine, viewtables.rs):
the world pack's own (schema 3), else the copy compiled into the engine, both built from
placewise-data's `datasets/worldviews`. Per feature (a countries row, a disputed area, an admin-1
row) and per view they give the country, the admin-1 (an admin-1 row, a unit only the view has
such as Hong Kong under CN, or none), whether the admin-1 polygon becomes the admin-2, whether the
feature is flagged disputed and who claims it, and names that differ by view, each naming the
decision of placewise-data's register that governs it (`Disputed.decision`, `Result.sources
["worldview"]`). A feature without entries is itself in every view.

`disputed` is reported for points in a disputed area (every one is flagged), or in an admin-1 the
tables flag (Russian-occupied Ukraine), not for a view's claim on a whole country (one view puts
all of mainland China in Taiwan). Packs without the worldviews layer fall back to whole polygons: a
polygon is disputed when the views disagree about it.
"""

import warnings
from functools import lru_cache

import numpy as np

from placewise.constants import lookup as const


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

    def answer(self, order, cidx, area, aidx=None):
        """Per point (country polygon cidx, disputed area or -1, admin1 row or -1): (row
        reported, -1 for none; the order entry that decided, an object array)."""
        rows, applied = self._engine.worldview_answer(list(order), cidx, area, aidx)
        return rows, np.array(applied, dtype=object)

    @lru_cache(maxsize=32)  # noqa: B019 - one Worldviews per Geocoder, a handful of orders
    def resolve(self, order):
        """Per country polygon as a whole: (rows it is reported as, -1 for none,). For points far
        offshore, which are in no disputed area."""
        return (self._engine.resolve(list(order)),)
