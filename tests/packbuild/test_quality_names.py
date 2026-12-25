"""packbuild.quality's `borrowed-name` check on small made-up layers, one defect each."""

from types import SimpleNamespace

import numpy as np

from packbuild import quality_names

ROWS = [  # id, name, latitude, the name a lookup shows
    ("motril", "Motril", 36.75, "Salobreña"),
    ("salobrena", "Salobreña", 36.74, "Salobreña"),
    ("miraflores", "Miraflores", -12.11, "san borja"),
    ("derry", "Londonderry County Borough", 55.0, "Derry"),
    ("derry-city", "Derry", 55.01, "Derry"),
    ("biliri", "Biliri", 9.86, "Billiri"),
    ("billiri", "Billiri", 9.87, "Billiri"),
    ("tbilisi", "Tbilisi", 41.7, "თბილისი"),
    ("far", "Alpha", 10.0, "Omega"),
    ("omega", "Omega", 40.0, "Omega"),
]


def _geo(rows):
    ids, names, lat, shown = (list(c) for c in zip(*rows, strict=True))
    columns = {"id": ids, "name": names, "asciiname": names, "country": ["XX"] * len(ids),
               "population": [100] * len(ids)}  # fmt: skip
    cities = SimpleNamespace(count=len(ids), lat=np.array(lat), lon=np.zeros(len(ids)), column=columns.get)
    layers = SimpleNamespace(
        layer={"world/cities": cities}.get,
        places=lambda refs, prefs: [SimpleNamespace(name=shown[r[1]]) for r in refs],
    )
    return SimpleNamespace(layers=layers, names=SimpleNamespace(prefs=lambda: None))


def test_a_town_shown_under_its_neighbours_name():
    found = quality_names.check_borrowed_names(_geo(ROWS))
    assert [(f.check, f.key) for f in found] == [
        ("borrowed-name", "motril"),
        ("borrowed-name", "miraflores"),
    ]
    assert found[0].text == "Motril (XX, 100 people) is shown as 'Salobreña', the name of salobrena nearby"


def test_every_chunk_is_read(monkeypatch):
    monkeypatch.setattr(quality_names, "CHUNK", 2)
    assert len(quality_names.check_borrowed_names(_geo(ROWS))) == 2
