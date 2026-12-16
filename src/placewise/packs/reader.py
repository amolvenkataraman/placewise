"""Open packs (docs/pack-format.md) and answer questions from them.

Opening reads only the JSON manifests; every array is memory-mapped on first use, so a pack costs
next to nothing until it is queried, and then only for the layers and columns touched. The layers
are `Layer` and `PointLayer` (_layer.py) and `PolygonLayer` (_polygon_layer.py).

Polygon geometry is planar in (lat, lon), with the even-odd rule over all rings of a feature. The
compiled reader (placewise._core, crates/placewise-pack) answers containment on the stored e7
integers, the query point rounded to e7 first, so the answer is exact and the same on every
platform; `verify` is its checksum pass too.
"""

from pathlib import Path

from placewise.constants import names as names_consts
from placewise.constants import packs as consts

from ._layer import CorePack, Layer, PackFormatError, PointLayer, read_json
from ._lazy import once
from ._names.index import NameIndex
from ._polygon_layer import PolygonLayer


class PackIntegrityError(ValueError):
    """A file is missing or doesn't match the checksum or size pack.json records for it."""


def open_pack(path, verify=False):
    """Open the pack at `path`: a directory (schemas 1 and 2) or a `.pw` file (schema 3).
    verify=True re-hashes every file (every section) first (slow for big packs; the store
    already verified them once after download)."""
    path = Path(path)
    if path.is_file():
        return _open_core(path, CorePack(path), verify)
    manifest = read_json(path / consts.PACK_JSON, consts.PACK_JSON)
    schema = manifest.get("schema")
    if schema not in consts.DIRECTORY_SCHEMAS:
        raise PackFormatError(
            f"{path}: pack schema {schema} is not supported; this placewise reads schemas "
            f"{sorted(consts.READABLE_SCHEMAS)} "
            "(update placewise, or download a pack built for it)"
        )
    for key in ("name", "version", "layers", "files"):
        if key not in manifest:
            raise PackFormatError(f"{path / consts.PACK_JSON}: missing {key!r}")
    layers = {}
    core = CorePack(path)
    for name in manifest["layers"]:
        meta = read_json(path / name / consts.LAYER_JSON, f"{name}/{consts.LAYER_JSON}")
        cls = {"point": PointLayer, "polygon": PolygonLayer}.get(meta.get("kind"), Layer)
        layers[name] = cls(path / name, meta, core)
    pack = Pack(path, manifest, layers, core)
    if verify:
        pack.verify()
    return pack


def open_remote(fetch, size, *, url=None, head_bytes=None, dir_sha256=None, block=4096):
    """A schema-3 pack read by range, never downloaded whole: `fetch(offset, length) -> bytes`
    reads the file (an HTTP Range request, say; the host's, as placewise has no network code in
    its core) and `size` is its length (the index's `size_bytes`). Every frame read is checked
    against the directory, whose hash is checked against the header, and the header's against
    `dir_sha256` (the index's) when given."""
    from placewise import _core

    try:
        core_pack = _core.Pack.remote(fetch, int(size), head_bytes=head_bytes, block=block)
    except _core.PackFormatError as err:
        raise PackFormatError(f"{url or 'remote pack'}: {err}") from None
    if dir_sha256 is not None and core_pack.dir_sha256 != dir_sha256:
        raise PackIntegrityError(f"{url or 'remote pack'}: its directory is not the one the index names")
    return _open_core(Path(url or "remote.pw"), CorePack(url or "remote.pw", core_pack), False)


def _open_core(path, core, verify):
    """A schema-3 pack, its manifests read through the compiled reader."""
    try:
        manifest = core.json(consts.PACK_JSON)
    except ValueError as err:
        raise PackFormatError(f"{path}: {err}") from None
    for key in ("name", "version", "layers"):
        if key not in manifest:
            raise PackFormatError(f"{path}: manifest is missing {key!r}")
    layers = {}
    for name in manifest["layers"]:
        meta = core.json(f"{name}/{consts.LAYER_JSON}")
        cls = {"point": PointLayer, "polygon": PolygonLayer}.get(meta.get("kind"), Layer)
        layers[name] = cls(path / name, meta, core)
    pack = Pack(path, manifest, layers, core)
    if verify:
        pack.verify()
    return pack


class Pack:
    def __init__(self, path, manifest, layers, core=None):
        self.path = Path(path)
        self._core = core if core is not None else CorePack(self.path)
        self.manifest = manifest
        self.name = manifest["name"]
        self.version = manifest["version"]
        self.schema = manifest["schema"]
        self.created = manifest.get("created")
        self.sources = tuple(manifest.get("sources", ()))
        self.files = manifest.get("files", {})  # schema 3 lists sections in its directory
        self.layers = layers

    def __getitem__(self, name):
        try:
            return self.layers[name]
        except KeyError:
            raise KeyError(
                f"pack {self.name!r} has no layer {name!r}; it has {', '.join(self.layers)}"
            ) from None

    def __contains__(self, name):
        return name in self.layers

    @once
    def names(self):
        """The pack's name index (a NameIndex for forward search), or None when it has none."""
        if self._core.schema3:
            meta = self._core.json(f"{names_consts.NAMES_DIR}/{names_consts.NAMES_JSON}")
            return None if meta is None else NameIndex(self.path / names_consts.NAMES_DIR, self, meta)
        if not (self.path / names_consts.NAMES_DIR / names_consts.NAMES_JSON).is_file():
            return None
        return NameIndex(self.path / names_consts.NAMES_DIR, self)

    def __iter__(self):
        return iter(self.layers.values())

    def __repr__(self):
        return f"<Pack {self.name}-{self.version}: {', '.join(self.layers)}>"

    def verify(self):
        """Re-hash every file pack.json lists; raise PackIntegrityError naming the first bad one."""
        from placewise import _core

        try:
            self._core.pack.verify()
        except _core.PackIntegrityError as err:
            raise PackIntegrityError(str(err)) from None

    @property
    def schema3(self):
        """Whether it is a schema-3 pack (one file)."""
        return self._core.schema3
