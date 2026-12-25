"""The world-regions pack (packbuild.metros.curated): regions drawn from finished packs' units, and
drafts kept out of everything unless asked for."""

import json

import pytest
from regions_kit import region

from packbuild import regions
from packbuild.metros import curated, official
from placewise.model import Feature, Outline


class Units:
    """An open layer of unit squares in a row: id -> its west edge."""

    def __init__(self, places, sources, own=None):
        self.places, self.sources, self.own = places, sources, own
        self.fields = {"id": "str"} | ({"source": "str"} if own else {})

    def column(self, name):
        return list(self.places) if name == "id" else self.own

    def feature(self, i):
        west = list(self.places.values())[i]
        return Feature((Outline(((((0, west), (1, west), (1, west + 1), (0, west + 1))),)),))


LAYERS = {
    "xaa/states": Units({"iso:XA-1": 0, "iso:XA-2": 1, "iso:XA-9": 5}, ("a", "b"), ["a", "a", "b"]),
    "world/admin1": Units({"iso:XA-1": 40, "iso:XA-3": 2, "iso:XA-4": 9}, ("ne",)),
}


def entry(**more):
    return region("region:three", ["iso:XA-1", "iso:XA-2", "iso:XA-3"], "FR", ("IDF",), **more)


def test_a_member_comes_from_the_first_layer_that_has_it():
    data = curated.layer([(list(LAYERS), [entry()])], LAYERS.get)
    (shape,) = data.features
    assert len(shape.outlines) == 1
    assert shape.outlines[0].contains(0.5, 0.5) and shape.outlines[0].contains(0.5, 2.5)
    assert not shape.outlines[0].contains(0.5, 40.5)
    assert data.sources == ("placewise-regions", "a", "ne")  # only of the units used
    with pytest.raises(ValueError, match="iso:XA-3"):
        curated.layer([(["xaa/states"], [entry()])], LAYERS.get)


def test_a_draft_is_left_out_unless_asked_for(tmp_path):
    doc = {"units": ["world/admin1"], "regions": [entry(status="draft")]}
    (tmp_path / "fra.json").write_text(json.dumps(doc))
    assert regions.load(tmp_path) == [] and curated.load(tmp_path) == []
    ((units, (kept,)),) = curated.load(tmp_path, drafts=True)
    assert units == ["world/admin1"] and kept["id"] == "region:three"
    doc["regions"][0]["status"] = "final"
    (tmp_path / "fra.json").write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="status 'final'"):
        regions.load(tmp_path)


def test_a_draft_metro_list_is_left_out_unless_asked_for(tmp_path):
    doc = dict.fromkeys(official.FIELDS, "x") | {"status": "draft", "metros": []}
    (tmp_path / "xaa.json").write_text(json.dumps(doc))
    assert official.load(tmp_path) == [] and len(official.load(tmp_path, drafts=True)) == 1
