"""Worldviews: the disputed-areas layer, and how the worldview tables appear in results.

What each view answers is data: placewise-data's `datasets/worldviews`, compiled into the packs'
worldview tables and into the engine (crates/placewise-engine, viewtables.rs); docs/worldviews.md.
"""

WORLDVIEWS = "worldviews"  # the world pack's layer of Natural Earth disputed areas (one row per area)
# Result.sources rule for an admin1 a view's table chose ("world/admin1:worldview")
WORLDVIEW_RULE = "worldview"
# Result.sources key naming the decision behind a contested answer ("world/worldview:0005")
SOURCE_KEY = "worldview"
# the source registry's id of the worldview dataset (Place.source of a view-only admin-1 unit)
SOURCE = "placewise-worldviews"

# A country pack column flagging features on ground only one view gives that country: the India
# pack's PIN areas outside de facto India answer only when the IN view decided the country.
IND_VIEW_ONLY = "india_view_only"

# Natural Earth's UN and World Bank columns: not views placewise offers (0.3.0). Both are empty
# (every row its own country) and the decision register has no such views; settings refuse them
# and the golden corpus does not ask them (docs/worldviews.md).
DROPPED_VIEWS = frozenset({"UN", "WB"})

# Build time: Natural Earth 5.1.2 spellings corrected in the worldviews layer.
AREA_NAMES = {"Shaksam Valley": "Shaksgam Valley", "Ilemi Triange": "Ilemi Triangle"}
