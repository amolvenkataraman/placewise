"""What the overrides package shares: the rule entries and how answers cite a rule. The rules
themselves run in the compiled core (crates/placewise-engine, `overrides`)."""

import dataclasses
from pathlib import Path

from placewise.constants import overrides as const
from placewise.model import Layer


@dataclasses.dataclass(frozen=True, slots=True)
class Entry:
    rule: object
    layer: Layer
    base_dir: Path | None  # relative GeoJSON paths in the rule resolve against this


def tag(origin):
    return f"{const.SOURCE_PREFIX}:{origin}" if origin else const.SOURCE_PREFIX
