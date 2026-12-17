"""The resolver's input (docs/pack-planning.md, "Resolver"): what a caller wants, validated and put
in a canonical order by placewise-store (crates/placewise-store/src/resolver/prefs.rs), and the two
matching rules every selection uses, from the same place."""

import json
from dataclasses import dataclass, field

from placewise import _core

LOCAL = "local"  # the languages people use there: always in the location packs, never a names pack
DE_FACTO = "de_facto"
DEFAULT_KINDS = ("base", "country")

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
        equal wishes give equal resolutions. Raises ResolveError."""
        doc = {
            "languages": list(languages),
            "regions": [r if isinstance(r, str) else list(r) for r in regions],
            "worldviews": list(worldviews),
            "kinds": list(kinds),
            "region_languages": [[s, list(t)] for s, t in (region_languages or {}).items()],
            "share_alike": bool(share_alike),
        }
        return cls.from_json(json.loads(_core.resolve_preferences(json.dumps(doc))))

    @classmethod
    def from_json(cls, doc):
        """Canonical preferences as placewise-store writes them."""
        return cls(
            languages=tuple(doc["languages"]),
            regions=tuple(r if isinstance(r, str) else tuple(r) for r in doc["regions"]),
            worldviews=tuple(doc["worldviews"]),
            kinds=tuple(doc["kinds"]),
            region_languages=tuple((s, tuple(t)) for s, t in doc["region_languages"]),
            share_alike=doc["share_alike"],
        )

    def to_json(self):
        """The form placewise-store (and npm's resolvePacks) reads."""
        return {
            "languages": list(self.languages),
            "regions": [r if isinstance(r, str) else list(r) for r in self.regions],
            "worldviews": list(self.worldviews),
            "kinds": list(self.kinds),
            "region_languages": [[s, list(t)] for s, t in self.region_languages],
            "share_alike": self.share_alike,
        }


def code_overlap(a, b):
    """Two codes overlap when equal or one is a subdivision of the other (IN and IN-TN)."""
    return _core.resolve_code_overlap(a, b)


def tag_matches(have, want):
    """Whether a pack's tag `have` answers a request for `want`: equal, or one a more specific
    form of the other (case-insensitive). "zh" takes zh-Hans and zh-Hant-HK; "pt-BR" takes pt."""
    return _core.resolve_tag_matches(have, want)
