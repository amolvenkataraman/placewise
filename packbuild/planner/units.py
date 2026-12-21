"""The planner's input (docs/pack-planning.md, "Input: the measurements"): units, the smallest pieces
of data a pack is made of, each measured or estimated, and the policy's thresholds.

A unit is one family's data for one region: `usa`'s layers for US, `world-postal`'s rows for DE,
the `zh-Hans` names of `world`'s features in HK. The planner never splits a unit; it decides which
units share a pack."""

import json
import re
from dataclasses import dataclass, field, fields
from pathlib import Path

MEASUREMENTS_SCHEMA = 1
MIB = 1 << 20

# what a unit holds, and how the planner groups it
LOCATION, NAMES, WORLDVIEW = "location", "names", "worldview"
KIND_CLASS = {
    "base": LOCATION,
    "admin": LOCATION,
    "country": LOCATION,
    "postal": LOCATION,
    "parks": LOCATION,
    "water": LOCATION,
    "notable": LOCATION,
    "towns": LOCATION,
    "names": NAMES,
    "worldview": WORLDVIEW,
}
PROVENANCES = ("measured", "derived", "placeholder")  # how a unit's size was obtained
REGION_PATTERN = r"\*|[A-Z]{2}|[A-Z]{2}-[A-Z0-9]{1,3}"
UNIT_ID_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_./-]*"
FAMILY_PATTERN = r"|[a-z0-9][a-z0-9-]*"
TAG_PATTERN = r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*"  # BCP-47 (private use "-x-..." too), as a pack name needs
# a names pack's own bytes, beside its units' (packbuild.localnames.ship.measure): its header and
# directory (about 4 KiB) and a manifest listing its languages and sources (1 to 20 KiB; 11.5 KiB
# on average over the 142 names packs of data 2026.11.1)
NAMES_PACK_BYTES = 8 * 1024
# GitHub's per-asset limit is 2 GiB; a pack must stay under it
MAX_ASSET_BYTES = 2 * 1024 * MIB - 1
# every release asset that is not a schema-3 pack (docs/pack-format.md, "index-v3.json"). No
# schema-2 archive: index.json is frozen at data 2026.11.1, and every release carries the same
# pointer to it (packbuild.frozen). packbuild.release writes every one beside the packs. The
# attestations are no asset: placewise-data's attest workflow stores them in GitHub's attestations
# API (ATTESTATIONS), and refuses a release holding a file its build manifest doesn't list
EXTRA_ASSETS = (
    "index-v3.json",
    "releases.json",
    "index.json",
    "SHA256SUMS",
    "build-manifest.json",
    "ATTRIBUTION.md",
    "DISCLAIMER.md",
    "plan.json",
    "coverage-<version>.json",
)
ATTESTATIONS = "GitHub's attestations API (placewise-data's attest workflow), not a release asset"


class PlanError(ValueError):
    """The measurements or the policy can't be planned as given."""


@dataclass(frozen=True)
class Thresholds:
    """`own`: a unit (or, for names and views, a whole thin family) at least this big gets a pack
    of its own; smaller ones are pooled. `pool`: the most one pooled pack holds."""

    own: int
    pool: int


@dataclass(frozen=True)
class Policy:
    budget: int = 800
    location: Thresholds = Thresholds(own=2 * MIB, pool=32 * MIB)
    names: Thresholds = Thresholds(own=256 * 1024, pool=4 * MIB)
    worldview: Thresholds = Thresholds(own=256 * 1024, pool=4 * MIB)
    extra_assets: tuple[str, ...] = EXTRA_ASSETS
    max_asset_bytes: int = MAX_ASSET_BYTES

    def thresholds(self, cls):
        return {LOCATION: self.location, NAMES: self.names, WORLDVIEW: self.worldview}[cls]

    def scaled(self, factor):
        """The same policy with every threshold `factor` times larger (the over-budget hint)."""

        def scale(t):
            pool = min(t.pool * factor, self.max_asset_bytes)
            return Thresholds(own=min(t.own * factor, pool), pool=pool)

        return Policy(
            self.budget,
            scale(self.location),
            scale(self.names),
            scale(self.worldview),
            self.extra_assets,
            self.max_asset_bytes,
        )

    def check(self):
        for cls in (LOCATION, NAMES, WORLDVIEW):
            t = self.thresholds(cls)
            if not 0 < t.own <= t.pool <= self.max_asset_bytes:
                raise PlanError(f"{cls} thresholds need 0 < own <= pool <= max_asset_bytes: {t}")
        if self.budget < len(self.extra_assets):
            raise PlanError(f"budget {self.budget} is smaller than the non-pack assets alone")


@dataclass(frozen=True)
class Unit:
    id: str
    kind: str
    region: str  # "*", ISO 3166-1 alpha-2 or ISO 3166-2
    bytes: int  # compressed, as published
    installed_bytes: int  # inflated
    family: str = ""  # location units: the pack-name suffix ("parks", "zip"; "" for country data)
    language: str | None = None  # names units: the BCP-47 tag
    worldview: str | None = None  # worldview units: the view
    target: str | None = None  # names and worldview units: the location unit they refer to
    layers: tuple[str, ...] = ()  # names units: the target's layers they name
    features: int = 0
    languages: tuple[tuple[str, int], ...] = ()  # tag -> entries, sorted by tag
    worldviews: tuple[str, ...] = ()  # views a location unit carries tables for
    requires: tuple[str, ...] = ()  # unit ids
    fallback: tuple[str, ...] = ()  # unit ids, in order
    sources: tuple[str, ...] = ()
    share_alike: bool = False
    bbox: tuple[float, float, float, float] | None = None  # south, west, north, east
    provenance: str = "measured"
    notes: str = field(default="", compare=False)

    @property
    def cls(self):
        return KIND_CLASS[self.kind]


def load(path):
    """(version, units, policy) from a measurements file."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse(doc)


def parse(doc):
    if doc.get("schema") != MEASUREMENTS_SCHEMA:
        raise PlanError(f"measurements schema must be {MEASUREMENTS_SCHEMA}, got {doc.get('schema')!r}")
    version = doc.get("version")
    if not isinstance(version, str):
        raise PlanError("measurements need a version")
    units = tuple(unit_from_dict(u) for u in doc.get("units", ()))
    policy = policy_from_dict(doc.get("policy", {}))
    return version, units, policy


def policy_from_dict(doc):
    base = Policy()
    kwargs = {}
    if doc.get("legacy_assets"):
        raise PlanError(
            "legacy_assets: no release publishes schema-2 archives any more (index.json is frozen at "
            "data 2026.11.1, packbuild.frozen)"
        )
    for key in ("budget", "max_asset_bytes"):
        if key in doc:
            kwargs[key] = int(doc[key])
    if "extra_assets" in doc:
        kwargs["extra_assets"] = tuple(doc["extra_assets"])
    for cls in (LOCATION, NAMES, WORLDVIEW):
        if cls in doc:
            t = base.thresholds(cls)
            kwargs[cls] = Thresholds(int(doc[cls].get("own", t.own)), int(doc[cls].get("pool", t.pool)))
    return Policy(**kwargs)


def unit_from_dict(doc):
    known = {f.name for f in fields(Unit)}
    if unknown := sorted(set(doc) - known):
        raise PlanError(f"unit {doc.get('id')!r}: unknown key(s) {', '.join(unknown)}")
    doc = dict(doc)
    for key in ("layers", "worldviews", "requires", "fallback", "sources"):
        if key in doc:
            doc[key] = tuple(doc[key])
    if "languages" in doc:
        doc["languages"] = tuple(sorted((str(k), int(v)) for k, v in doc["languages"].items()))
    if doc.get("bbox") is not None:
        doc["bbox"] = tuple(float(v) for v in doc["bbox"])
    try:
        unit = Unit(**doc)
    except TypeError as exc:
        raise PlanError(f"unit {doc.get('id')!r}: {exc}") from None
    validate(unit)
    return unit


def unit_to_dict(unit):
    out = {"id": unit.id, "kind": unit.kind, "region": unit.region, "bytes": unit.bytes}
    out["installed_bytes"] = unit.installed_bytes
    for f in fields(Unit):
        value = getattr(unit, f.name)
        if f.name in out or value == f.default:
            continue
        out[f.name] = (
            dict(value) if f.name == "languages" else list(value) if isinstance(value, tuple) else value
        )
    return out


def validate(unit):
    def fail(msg):
        raise PlanError(f"unit {unit.id!r}: {msg}")

    if not re.fullmatch(UNIT_ID_PATTERN, unit.id):
        fail("id must be letters, digits and . _ / -")
    if unit.kind not in KIND_CLASS:
        fail(f"kind must be one of {', '.join(sorted(KIND_CLASS))}")
    if not re.fullmatch(REGION_PATTERN, unit.region):
        fail(f"region {unit.region!r} must be *, an ISO 3166-1 alpha-2 or an ISO 3166-2 code")
    if not re.fullmatch(FAMILY_PATTERN, unit.family):
        fail(f"family {unit.family!r} must be lower-case letters, digits and -")
    for key in ("bytes", "installed_bytes", "features"):
        value = getattr(unit, key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            fail(f"{key} must be a whole number >= 0")
    if unit.provenance not in PROVENANCES:
        fail(f"provenance must be one of {', '.join(PROVENANCES)}")
    if unit.cls == NAMES:
        if not unit.language or not re.fullmatch(TAG_PATTERN, unit.language):
            fail("a names unit needs a BCP-47 language")
        if not unit.target:
            fail("a names unit needs the location unit it names (target)")
    if unit.cls == WORLDVIEW and not (unit.worldview and unit.target):
        fail("a worldview unit needs its worldview and the location unit it refers to (target)")
    if unit.cls == LOCATION and (unit.language or unit.target):
        fail("a location unit has no language or target")
    if unit.cls == LOCATION and not unit.family and unit.kind not in ("base", "country"):
        fail(f"a {unit.kind} unit needs a family (its packs' name suffix)")
    if unit.bbox is not None and len(unit.bbox) != 4:
        fail("bbox is south, west, north, east")
