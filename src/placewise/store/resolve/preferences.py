"""The resolver's input (docs/pack-planning.md, "Resolver"): what a caller wants, validated and put
in a canonical order, and the two matching rules every selection uses: does a pack touch a region,
and does a pack's language tag answer a requested one."""

import re
from dataclasses import dataclass, field

from .errors import ResolveError
from .index import COVERS_WORLD, NAMES, WORLDVIEW

LOCAL = "local"  # the languages people use there: always in the location packs, never a names pack
DE_FACTO = "de_facto"
DEFAULT_KINDS = ("base", "country")
_CODE = re.compile(r"[A-Z]{2}(-[A-Z0-9]{1,3})?")
_TAG = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*")

BBox = tuple[float, float, float, float]  # south, west, north, east; west > east crosses 180°


@dataclass(frozen=True)
class Preferences:
    """`regions`: ISO 3166-1 alpha-2, ISO 3166-2, "*" or a bbox; none means only world-wide
    packs. `languages`: BCP-47 tags and `local`. `kinds`: location pack kinds (names and
    worldview packs follow from languages and worldviews). `region_languages`: the operator's
    per-region overrides (IN-TN -> ta, en), which need their names too. `share_alike`: opt in to
    share-alike (`-sa`, ODbL) packs (data.share_alike); without it none is ever chosen."""

    languages: tuple[str, ...] = (LOCAL,)
    regions: tuple[str | BBox, ...] = ()
    worldviews: tuple[str, ...] = (DE_FACTO,)
    kinds: tuple[str, ...] = DEFAULT_KINDS
    region_languages: tuple[tuple[str, tuple[str, ...]], ...] = field(default=())
    share_alike: bool = False

    @classmethod
    def make(
        cls,
        languages=(LOCAL,),
        regions=(),
        worldviews=(DE_FACTO,),
        kinds=DEFAULT_KINDS,
        region_languages=None,
        share_alike=False,
    ):
        """Validated preferences in canonical order (duplicates dropped, codes upper-cased), so
        equal wishes give equal resolutions."""
        langs = tuple(dict.fromkeys(_tag(t) for t in languages))
        codes = sorted({_region(r) for r in regions if not _is_bbox(r)})
        boxes = sorted({_bbox(r) for r in regions if _is_bbox(r)})
        if bad := sorted({k for k in kinds if k in (NAMES, WORLDVIEW)}):
            raise ResolveError(
                f"kinds can't include {', '.join(bad)}: they follow from languages and worldviews"
            )
        overrides = tuple(
            sorted(
                (_region(scope), tuple(dict.fromkeys(_tag(t) for t in tags)))
                for scope, tags in (region_languages or {}).items()
            )
        )
        return cls(
            languages=langs,
            regions=(*codes, *boxes),
            worldviews=tuple(sorted(set(worldviews))),
            kinds=tuple(sorted(set(kinds))),
            region_languages=overrides,
            share_alike=bool(share_alike),
        )


def _is_bbox(region):
    return not isinstance(region, str)


def _region(code):
    if not isinstance(code, str):
        raise ResolveError(f"region {code!r} must be a code or a bbox")
    if code == COVERS_WORLD:
        return code
    if not _CODE.fullmatch(code.upper()):
        raise ResolveError(
            f"region {code!r} must be *, an ISO 3166-1 alpha-2 or an ISO 3166-2 code, or a bbox"
        )
    return code.upper()


def _bbox(box):
    try:
        south, west, north, east = (float(v) for v in box)
    except (TypeError, ValueError):
        raise ResolveError(f"bbox {box!r} must be four numbers: south, west, north, east") from None
    if not (-90 <= south <= north <= 90 and -180 <= west <= 180 and -180 <= east <= 180):
        raise ResolveError(
            f"bbox {box!r} is out of range (south <= north in -90..90, longitudes in -180..180)"
        )
    return (south, west, north, east)


def _tag(tag):
    if tag == LOCAL:
        return tag
    if not isinstance(tag, str) or not _TAG.fullmatch(tag):
        raise ResolveError(f"language {tag!r} must be a BCP-47 tag or {LOCAL!r}")
    return tag


def describe(region):
    return region if isinstance(region, str) else "bbox " + ",".join(f"{v:g}" for v in region)


def code_overlap(a, b):
    """Two codes overlap when equal or one is a subdivision of the other (IN and IN-TN)."""
    if COVERS_WORLD in (a, b):
        return True
    return a == b or a.startswith(b + "-") or b.startswith(a + "-")


def touches(pack, region):
    """Whether `pack` has data for `region` (a code, "*" or a bbox)."""
    if pack.worldwide or region == COVERS_WORLD:
        return True
    if isinstance(region, str):
        return any(code_overlap(c, region) for c in pack.covers)
    if pack.bbox is None:
        raise ResolveError(f"pack {pack.name!r} has no bbox, which a bbox region needs")
    return _intersects(pack.bbox, region)


def _intersects(a, b):
    if a[0] > b[2] or b[0] > a[2]:
        return False
    return any(lo1 <= hi2 and lo2 <= hi1 for lo1, hi1 in _spans(a) for lo2, hi2 in _spans(b))


def _spans(box):
    west, east = box[1], box[3]
    return [(west, east)] if west <= east else [(west, 180.0), (-180.0, east)]


def tag_matches(have, want):
    """Whether a pack's tag `have` answers a request for `want`: equal, or one a more specific
    form of the other (case-insensitive). "zh" takes zh-Hans and zh-Hant-HK; "pt-BR" takes pt."""
    have, want = have.lower(), want.lower()
    return have == want or have.startswith(want + "-") or want.startswith(have + "-")
