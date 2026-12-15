"""The pack resolver (placewise#21, docs/pack-planning.md): from a caller's languages, regions,
worldviews and feature kinds, the ordered set of packs of one data release they need, with sizes
and the reason for each. Pure: the Python reference for the Rust `placewise-store` port.

    prefs = Preferences.make(languages=["local", "zh-Hans"], regions=["HK"])
    resolution = resolve(index_v3_doc, prefs, installed={"world": "2027.01"})
"""

from .errors import MixedVersionError, ResolveError
from .preferences import Preferences
from .resolve import Choice, Gap, Resolution, resolve

__all__ = ["Choice", "Gap", "MixedVersionError", "Preferences", "Resolution", "ResolveError", "resolve"]
