"""A small index-v3.json for the resolver's tests: the world, world-admin, a few country packs, a
postal pack, names packs and an official-boundary worldview pack, all of release 2027.01."""

VERSION = "2027.01"
WORLD_BOX = [-90, -180, 90, 180]


def pack(kind, covers, size, bbox=None, languages=(), worldviews=(), requires=(), fallback=()):
    return {
        "url": "…",
        "kind": kind,
        "covers": list(covers),
        "bbox": bbox or WORLD_BOX,
        "languages": dict.fromkeys(languages, 100),
        "worldviews": list(worldviews),
        "requires": list(requires),
        "fallback": list(fallback),
        "size_bytes": size,
        "installed_bytes": 2 * size,
        "head_bytes": size // 100,
    }


def index(**extra):
    packs = {
        "world": pack("base", ["*"], 20_000, languages=["en"], worldviews=["de_facto", "CN", "IN", "US"]),
        "world-admin": pack(
            "admin", ["*"], 4_500, languages=["en", "zh-Hans", "ta"], worldviews=["de_facto", "IN"]
        ),
        "world-water": pack("water", ["*"], 40_000, languages=["en"]),
        "hkg": pack(
            "country", ["HK"], 800, [22.1, 113.8, 22.6, 114.5], ["zh-Hant-HK", "en"], fallback=["world"]
        ),
        "chn": pack("country", ["CN"], 14_000, [18, 73, 54, 135], ["zh-Hans", "en"], fallback=["world"]),
        "ind": pack(
            "country", ["IN"], 25_000, [6, 68, 36, 98], ["hi", "en", "ta"], ["IN"], fallback=["world"]
        ),
        "usa": pack("country", ["US"], 41_000, [18, -180, 72, -66], ["en"], fallback=["world"]),
        "usa-zip": pack("postal", ["US"], 36_000, [18, -180, 72, -66], requires=["usa"]),
        "melanesia": pack("country", ["FJ", "PG"], 2_600, [-22, 140, -1, -178], ["en"], fallback=["world"]),
        "world-names-zh-hans-eastern-asia": pack(
            "names", ["CN", "HK", "MO", "TW"], 600, [18, 73, 54, 135], ["zh-Hans"], requires=["world"]
        ),
        "hkg-names-zh-hans": pack(
            "names", ["HK"], 40, [22.1, 113.8, 22.6, 114.5], ["zh-Hans"], requires=["hkg"]
        ),
        "ind-names-ta": pack("names", ["IN"], 500, [6, 68, 36, 98], ["ta"], requires=["ind"]),
        "world-names-ta": pack("names", ["*"], 300, languages=["ta"], requires=["world"]),
        "world-names-pt": pack("names", ["*"], 1_300, languages=["pt"], requires=["world"]),
        "world-view-in": pack("worldview", ["*"], 900, worldviews=["IN"], requires=["world"]),
    }
    packs.update(extra)
    return {
        "schema": 3,
        "version": VERSION,
        "assets": {"count": len(packs) + 8, "budget": 800},
        "packs": packs,
    }
