"""packbuild.quality's `borrowed-name` and `described-name` checks on small made-up layers."""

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
    return SimpleNamespace(layers=layers, names=SimpleNamespace(prefs=lambda languages: None))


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


def test_a_town_shown_under_a_title_of_it():
    rows = [
        ("zumpango", "Zumpango", 19.8, "Municipio de Zumpango"),
        ("ston", "Ston", 42.8, "Općina Ston"),
        ("bagcilar", "Bağcılar", 41.0, "Bağcılar (şehir)"),
        ("utica", "Útica", 5.2, "v"),
        ("juarez", "Juárez", 31.7, "Ciudad Juárez"),
        ("guayabal", "Guayabal (Armero)", 5.0, "Armero (Guayabal)"),
        ("tsu", "Tsu", 34.7, "津"),
        ("seville", "Seville", 37.4, "Sevilla"),
        ("mexico", "Ciudad de México", 19.4, "Mexico City"),
        ("cuenca", "Cuenca", -2.9, "Cuenca, Ecuador"),
        ("huaniqueo", "Huaniqueo de Morales", 19.9, "Municipio de Huaniqueo"),
        ("washington", "Washington", 38.9, "Washington, D.C."),
    ]
    found = quality_names.check_described_names(_geo(rows))
    assert [f.key for f in found] == ["zumpango", "ston", "bagcilar", "utica", "cuenca", "huaniqueo"]
    assert found[0].text == "Zumpango (XX, 100 people) is shown as 'Municipio de Zumpango'"


def test_a_title_in_english_alone_is_found_too():
    geo = _geo([("temamatla", "Temamatla", 19.2, "Temamatla")])
    shown = {None: "Temamatla", ("en",): "Temamatla Municipality"}
    geo.names.prefs = lambda languages: languages
    geo.layers.places = lambda refs, prefs: [SimpleNamespace(name=shown[prefs]) for _ in refs]
    (found,) = quality_names.check_described_names(geo)
    assert found.text == "Temamatla (XX, 100 people) is shown as 'Temamatla Municipality' in English"
