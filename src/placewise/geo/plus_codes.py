"""Plus codes (Open Location Code): Google's open grid codes such as "8FVC9G8F+6W", and the short
form ("9G8F+6W") that only makes sense next to a nearby place.

Follows the official specification and passes its test data:
https://github.com/google/open-location-code/blob/main/Documentation/Specification/specification.md

Computed in Rust (geocoordinates, through crates/placewise-py, geo/cells.rs), in whole cells, so the
result matches the reference implementations exactly instead of drifting with float division.
"""

from dataclasses import dataclass

from placewise import _core
from placewise.constants.plus_codes import DEFAULT_LENGTH, MAX_DIGITS, MIN_SHORTENABLE_LENGTH, PADDING

from .codes import strings


@dataclass(frozen=True)
class CodeArea:
    """The cell a plus code names: its edges and centre in degrees, and its digit count.

    The north and east edges belong to the neighbouring cells, except at the north pole."""

    south: float
    west: float
    north: float
    east: float
    centre_lat: float
    centre_lon: float
    length: int


def encode(lat, lon, length=DEFAULT_LENGTH):
    """Plus code of a point, `length` digits long (2, 4, 6, 8, 10, or any of 11-15; longer is
    treated as 15). Latitude is clipped to [-90, 90] and longitude wrapped; arrays give string arrays."""
    return strings(_core.plus_encode, lat, lon, length)


def decode(code):
    """The `CodeArea` of a full plus code (case-insensitive; digits past the 15th are ignored)."""
    south, west, north, east = _core.plus_decode(code)
    return CodeArea(south, west, north, east, (south + north) / 2, (west + east) / 2, _digits(code))


def is_valid(code):
    """Whether the string is a plus code, full or short."""
    return isinstance(code, str) and _core.plus_is_full(code) is not None


def is_short(code):
    """Whether the string is a valid short code (leading digits dropped; needs a reference place)."""
    return isinstance(code, str) and _core.plus_is_full(code) is False


def is_full(code):
    """Whether the string is a valid full code that names a real place on the globe."""
    return isinstance(code, str) and _core.plus_is_full(code) is True


def shorten(code, ref_lat, ref_lon):
    """The shortest form of a full code that still recovers to it from near (ref_lat, ref_lon):
    4, 6 or 8 leading digits dropped, or the code unchanged if the reference is too far away."""
    short = _core.plus_shorten(code, ref_lat, ref_lon)
    if PADDING in code:
        raise ValueError(f"padded plus codes cannot be shortened: {code!r}")
    if _digits(code) < MIN_SHORTENABLE_LENGTH:
        raise ValueError(f"plus codes shorter than {MIN_SHORTENABLE_LENGTH} digits cannot be shortened")
    return code.strip().upper() if short is None else short


def recover_nearest(short_code, ref_lat, ref_lon):
    """The full code nearest (ref_lat, ref_lon) that ends in `short_code`. A full code comes back
    upper-cased and otherwise unchanged."""
    return _core.plus_recover(short_code, ref_lat, ref_lon)


def _digits(code):
    return min(sum(c.isalnum() and c != PADDING for c in code), MAX_DIGITS)
