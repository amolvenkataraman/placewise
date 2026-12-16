"""Share-alike (`-sa`) packs are opt-in (docs/share-alike.md): OpenStreetMap data under the ODbL
ships only in packs named `<name>-sa`, and placewise installs, fetches or opens them only when
`data.share_alike` is set. Nothing is ODbL by default."""

from placewise.constants.packs import SHARE_ALIKE_REFUSAL, SHARE_ALIKE_SUFFIX


def is_share_alike(name, manifest=None):
    """Whether a pack is share-alike: its name ends in `-sa`, or its manifest (or index-v3 entry)
    says `share_alike: true`."""
    if str(name).endswith(SHARE_ALIKE_SUFFIX):
        return True
    return bool(manifest.get("share_alike")) if isinstance(manifest, dict) else False


def pack_is_share_alike(pack):
    """is_share_alike for an opened Pack (its name, and its manifest where it has one)."""
    manifest = getattr(pack, "manifest", None)
    return is_share_alike(getattr(pack, "name", ""), manifest if isinstance(manifest, dict) else None)


def refusal(name):
    """The one message every refusal of a share-alike pack gives."""
    return f"pack {name!r} {SHARE_ALIKE_REFUSAL}"


def check_packs(packs, allowed):
    """Raise ValueError naming data.share_alike when `packs` (opened) hold a share-alike pack and
    `allowed` is false."""
    if allowed:
        return
    for p in packs:
        if pack_is_share_alike(p):
            raise ValueError(refusal(p.name))
