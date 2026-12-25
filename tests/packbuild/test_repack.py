"""packbuild.repack: a published pack with its names by today's rules, everything else as it was."""

import numpy as np

from packbuild import repack
from packbuild.admin2 import packs
from packbuild.pack3.convert import convert
from placewise.model import Feature, Outline
from placewise.packs import LayerData, open_pack

NAMES = ["n.a349", "Salto", "dellâ€™Alta"]


def _published(out):
    square = [((y, x), (y, x + 1), (y + 1, x + 1), (y, x)) for x, y in ((0, 0), (3, 1), (6, 2))]
    layer = LayerData(
        "admin2",
        "polygon",
        {"id": ["u:1", "u:2", "u:3"], "name": NAMES, "country": ["UY"] * 3, "name_es": NAMES},
        ("ocha-cod-ab",),
        features=[Feature((Outline((ring,)),), {}, f"u:{i}") for i, ring in enumerate(square, 1)],
    )
    about = {"kind": "country", "covers": ["UY"]}
    target = out / "south-2026.12.pw"
    convert(packs.write(out, "south", "2026.12", [layer], [], about), target)
    return target


def test_no_name_is_no_name_and_the_index_follows(tmp_path):
    source = _published(tmp_path)
    assert repack.main([str(source), "--out", str(tmp_path / "out"), "--version", "2026.12.2"]) == 0
    old, new = open_pack(source), open_pack(tmp_path / "out" / "south-2026.12.2.pw")
    name = dict(zip(new["admin2"].column("id"), new["admin2"].column("name"), strict=True))
    assert name == {"u:1": "", "u:2": "Salto", "u:3": "dell’Alta"}
    assert new["admin2"].column("name_es").tolist() == new["admin2"].column("name").tolist()
    assert len(old.names.exact("n.a349")) == 1 and len(new.names.exact("n.a349")) == 0
    assert len(new.names.exact("dell’Alta")) == 1 and len(new.names.exact("Salto")) == 1
    for rel in ("lat", "lon", "ring", "part", "feature"):
        a, b = (p["admin2"]._array(f"geom/{rel}.npy") for p in (old, new))
        assert np.array_equal(a, b)
    assert new["admin2"].column("id").tolist() == old["admin2"].column("id").tolist()
