"""Time zones (docs/naming.md, "Time zones"): from the zones the packs give their admin units, and
from the `timezones` layers of packs built before the zones moved onto those units (zones.py, the
compiled engine's timezones.rs); at sea, beyond every territorial sea, the nautical zone of the
longitude (nautical.py)."""

from .zones import Timezones

__all__ = ["Timezones"]
