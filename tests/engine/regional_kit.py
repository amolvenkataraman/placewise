"""A schema-3 release of regional packs (docs/pack-planning.md) over lookup_kit's synthetic world,
with real countries' codes on its invented places so that regions mean something:

Japan (JP, Alphaland)     jpn (admin 2), jpn-postal
Germany (DE, Betaland)    western-europe (admin 2), western-europe-postal
Australia (AU, Gammaland) no country pack; its postcodes are in the world-postal pool
world-names-de            the German name of Alpha City
"""

import contextlib
import json

import lookup_kit
from lookup_kit import box_feature
from postal_kit import ROWS, postal_layer

from packbuild.pack3 import index as pack3_index
from packbuild.pack3 import names as pack3_names
from packbuild.pack3.convert import convert, fids, section_list
from placewise import _core
from placewise.constants import naming as naming_const
from placewise.packs import LayerData, write_pack

VERSION = "2026.11"
CODES = {"XA": "JP", "XB": "DE", "XC": "AU"}
JAPAN, GERMANY, AUSTRALIA = (0.75, -139.5), (0.5, -138.98), (2.25, -139.75)


@contextlib.contextmanager
def _real_codes(monkeypatch):
    with monkeypatch.context() as m:
        countries = [(f"iso:{CODES[c[2]]}", c[1], CODES[c[2]], *c[3:]) for c in lookup_kit.COUNTRIES]
        m.setattr(lookup_kit, "COUNTRIES", countries)
        m.setattr(lookup_kit, "ADMIN1", [(*a[:2], CODES[a[2]], *a[3:]) for a in lookup_kit.ADMIN1])
        m.setattr(lookup_kit, "CITIES", [(*c[:4], CODES[c[4]], *c[5:]) for c in lookup_kit.CITIES])
        yield


def _postal(out, name, code):
    rows = [(r[0], r[1], r[2], CODES[r[3]], *r[4:]) for r in ROWS if CODES[r[3]] == code]
    about = {"kind": "postal", "covers": [code], "requires": [], "fallback": ["world"]}
    return write_pack(out, name, VERSION, [postal_layer(rows)], created=lookup_kit.CREATED, about=about)


def _admin2(out, name, code, unit, box):
    columns = {"id": [f"t:{name}"], "name": [unit], "country": [code], "type": [""]}
    layer = LayerData(naming_const.ADMIN2_LAYER, "polygon", columns, ("synthetic",),
                      features=[box_feature(*box, fid=f"t:{name}")])  # fmt: skip
    about = {"kind": "country", "covers": [code], "requires": [], "fallback": ["world"]}
    return write_pack(out, name, VERSION, [layer], created=lookup_kit.CREATED, about=about)


def _names_de(out):
    table = {"geonames:1": ("", [("de", "Alphastadt", "official", "wikidata")])}
    enc = pack3_names.Encoder()
    enc.add("cities", table)
    sections = {f"cities/{k}": v for k, v in enc.keyed(table, fids).items()}
    languages, names = enc.manifest({})
    manifest = {
        "schema": 3, "name": "world-names-de", "version": VERSION, "kind": "names", "covers": ["JP"],
        "requires": ["world"], "fallback": [], "sources": ["wikidata"], "targets": {"cities": "world"},
        "layers": {}, "languages": languages, "names": names,
    }  # fmt: skip
    path = out / f"world-names-de-{VERSION}.pw"
    _core.write_pw(json.dumps(manifest), section_list(sections), str(path), compress=False)
    return path


def write_release(root, monkeypatch):
    """`root`/release: every pack as a `.pw`, index-v3.json, and an index.json listing nothing (a
    release's index.json stays at the last schema-2 one). Returns index.json's URL."""
    built, out = root / "built", root / "release"
    out.mkdir(parents=True)
    with _real_codes(monkeypatch):
        packs = [lookup_kit.write_world(built)]
    packs += [
        _postal(built, "jpn-postal", "JP"),
        _postal(built, "western-europe-postal", "DE"),
        _postal(built, "world-postal", "AU"),
        _admin2(built, "jpn", "JP", "Alpha District", (0, -140, 1, -139)),
        _admin2(built, "western-europe", "DE", "Beta Kreis", (0, -139, 1, -138)),
    ]
    files = []
    for pack in packs:
        files.append(out / f"{pack.name}.pw")
        convert(pack, files[-1], level=1)
    files.append(_names_de(out))
    pack3_index.write(out, files, budget=800, assets=len(files))
    (out / "index.json").write_text(json.dumps({"schema": 1, "packs": {}}))
    return (out / "index.json").as_uri()
