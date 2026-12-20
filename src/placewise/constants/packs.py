"""Pack format, schema 2 (docs/pack-format-schema2.md): names, numbers and limits shared by the
writer and the reader."""

SCHEMA = 2  # the pack format version this code writes (2: grids cover only each layer's extent)
READABLE_SCHEMAS = frozenset({1, 2, 3})  # what this code reads; schema-1 packs have full-world grids;
# schema 3 is one file (`.pw`, docs/pack-format-schema2.md), read by placewise._core
DIRECTORY_SCHEMAS = frozenset({1, 2})  # the schemas of pack directories (and of index.json entries)
INDEX_SCHEMA = 1  # index.json layout, unchanged by pack schema 2
E7 = 10_000_000  # coordinates are stored as int32 degrees x 10^7 (~1 cm)
COORDS = "e7"
DEFAULT_CELL_DEG = 1.0  # polygon grid cell; ~64 800 cells covers the world in ~0.5 MB of offsets

KINDS = ("point", "polygon")
FIELD_TYPES = ("str", "i1", "i2", "i4", "i8", "u1", "u2", "u4", "f4", "f8", "bool")
INT_TYPES = ("i1", "i2", "i4", "i8", "u1", "u2", "u4")
REQUIRED_FIELDS = ("id", "name")

# derived ids (docs/pack-format-schema2.md, "Derived ids"): a layer may build its ids from a template over
# its other str fields; the rows the template doesn't fit keep theirs in these files of col/, and
# a template fitting no more than half the rows isn't used (the column is stored as usual)
ID_EXCEPTION_ROWS = "id.except_rows"  # file stems: col/id.except_rows.npy ...
ID_EXCEPTION_IDS = "id.except_ids"
ID_MAX_EXCEPTION_SHARE = 0.5
ID_REPEAT_NUMBER = "{n}"  # in an id template's repeat text: the row's number among its equals

# CalVer: YYYY.MM, plus .N (N >= 1) for re-releases in the same month
VERSION_PATTERN = r"\d{4}\.(0[1-9]|1[0-2])(\.[1-9]\d*)?"
# names become directory and file names, so they stay portable and can't climb out of the pack
NAME_PATTERN = r"[a-z0-9][a-z0-9_-]*"
FIELD_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*"

PACK_JSON = "pack.json"
INDEX_JSON = "index.json"
LAYER_JSON = "layer.json"
STRINGS_BIN = "strings.bin"
STRINGS_IDX = "strings.idx.npy"
COL_DIR = "col"
GEOM_DIR = "geom"
GRID_DIR = "grid"
GRID_META = "meta.json"
ARCHIVE_SUFFIX = ".tar.xz"
# xz compression of release archives: preset 9 (64 MiB dictionary) with LZMA's literal coding
# set for 4-byte values (lc=0, lp=2, pb=2), since packs are mostly int32 coordinate arrays: about
# 2% smaller than plain preset 9 on the 2026.11 packs, and read by any xz decoder
ARCHIVE_LZMA2 = {"preset": 9, "lc": 0, "lp": 2, "pb": 2}
# packs (and source-registry regions) for a group of countries rather than one: "eur-parks". The
# name says nothing about which countries: pack.json's `covers` lists them (docs/pack-format-schema2.md)
MULTI_COUNTRY_REGIONS = {"eur": "Europe: EEA member and cooperating countries"}
# share-alike data (constants.licences.SHARE_ALIKE) ships only in packs named <name>-sa
SHARE_ALIKE_SUFFIX = "-sa"
# the setting that opts in to them (DataSettings.share_alike): named in every refusal
SHARE_ALIKE_SETTING = "data.share_alike"
SHARE_ALIKE_REFUSAL = (
    "is a share-alike pack (OpenStreetMap, ODbL 1.0) and share-alike packs are opt-in: set "
    "data.share_alike = true (placewise data share-alike on, PLACEWISE_DATA_SHARE_ALIKE=1) to use it "
    "(docs/share-alike.md)"
)

HASH_CHUNK = 1 << 20  # bytes read at a time when checksumming
