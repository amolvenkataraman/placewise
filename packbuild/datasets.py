"""Where the curated datasets live: placewise-data's `datasets/` folder, in a checkout beside this
repository (`../placewise-data/datasets`), or wherever $PACKBUILD_DATASETS points.

The datasets (country groups, regions, names and aliases, airports' cities ...) are maintained
by hand in the data repository under CC BY 4.0. The package never reads them: packbuild validates
them and generates the offline copies the package ships (constants/countries/groups.py,
regions.py, city_aliases.py) and the packs' curated layers.
"""

import os
from pathlib import Path

ENV_DIR = "PACKBUILD_DATASETS"  # not PLACEWISE_*: placewise's config loader rejects unknown ones
REPO = Path(__file__).resolve().parents[1]
# placewise's own sources (the registry's `placewise-*` ids) and the folders of the datasets each is
# made of: their date is the last commit that changed them (packbuild.freshness)
OWN = {
    "placewise-country-groups": ("country_groups",),
    "placewise-names": ("names", "airports"),
    "placewise-regions": ("regions",),
    "placewise-timezones": ("timezones",),
    "placewise-worldviews": ("worldviews",),
}


def root():
    """The datasets folder."""
    env = os.environ.get(ENV_DIR)
    return Path(env).expanduser() if env else REPO.parent / "placewise-data" / "datasets"


def path(*parts):
    """A path inside the datasets folder."""
    return root().joinpath(*parts)
