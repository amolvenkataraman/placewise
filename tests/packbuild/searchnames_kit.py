"""A names table and the world pack of tests/search augmented with it (packbuild.searchnames), for
the tests of a location pack's search index and of a names pack's (invented places, nothing real)."""

import gzip

from packbuild import names as index_names
from packbuild import searchnames
from placewise.packs import write_pack
from tests.search.search_kit import CREATED, world_layers

# (pack, layer, id, region, tag, text, kind, source, where)
ROWS = [
    ("world", "cities", "geonames:1", "XA", "en", "Alpha City", "local", "cldr", "location"),
    ("world", "cities", "geonames:1", "XA", "ja", "アルファシティ", "local", "wikidata", "location"),
    ("world", "cities", "geonames:1", "XA", "ar", "مدينة ألفا", "local", "wikidata", "location"),
    ("world", "cities", "geonames:1", "XA", "ru", "Альфа-Сити", "official", "geonames", "location"),
    ("world", "cities", "geonames:1", "XA", "zh-Hant", "阿爾法灣市", "alias", "geonames", "location"),
    ("world", "cities", "geonames:1", "XA", "vi", "Thành phố Anpha", "local", "geonames", "location"),
    ("world", "cities", "geonames:1", "XA", "hi", "अल्फ़ा नगर", "local", "wikidata", "location"),
    ("world", "cities", "geonames:3", "XB", "de", "Betastadt", "local", "wikidata", "names"),
    ("world", "cities", "geonames:3", "XB", "zh-Hans", "贝塔镇", "local", "wikidata", "names"),
    ("world", "cities", "geonames:999", "XB", "de", "Nirgendwo", "local", "wikidata", "location"),
    ("other", "cities", "geonames:1", "XA", "de", "Anderswo", "local", "wikidata", "location"),
]


def tsv(path, rows=ROWS):
    """A names table file of `rows`."""
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("\t".join(searchnames.COLUMNS) + "\n")
        for r in rows:
            f.write("\t".join(r) + "\n")
    return path


def build(root):
    """(root, the world pack, the names table file, the world pack augmented with it)."""
    layers = world_layers()
    world = write_pack(
        root / "in", "world", "2026.11", layers, created=CREATED, names=index_names.for_pack("world", layers)
    )
    names = tsv(root / "names-2026.11.tsv.gz")
    return root, world, names, searchnames.augment(world, names, root / "out")
