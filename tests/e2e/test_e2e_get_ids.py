"""get() over the real packs: every place's id, of every layer of every pack, answers with that
place (#60). get() found a place only through the search index, so a row the index leaves out had
an id nothing could ask for: data 2026.12.1 left out about 399,000 (packbuild/quality.py, `ids`),
India's 320 PIN-area pieces flagged `india_view_only` among them. Since #61 get() finds them too.

What placewise-data's known-gaps.json excuses for packbuild.quality's `ids` check passes (a
checkout beside this repository, or $PACKBUILD_DATASETS's parent); without one, nothing is excused.
An id with space around it can't be asked for, since get() strips its input: that is a pack's
fault (placewise-data#26) and xfails these tests until known-gaps.json lists it; any other finding
fails. The Rust Geocoder, the JSON session and the npm package ask the same compiled `Search::get`
that Python's get() does here. Skipped when a pack isn't built.
"""

from functools import cache, lru_cache
from types import SimpleNamespace

import pytest
from e2e_kit import packs_dirs, require_packs, with_zip

from packbuild import datasets, quality, quality_ids
from placewise.model.settings import DataSettings, Settings
from placewise.store.paths import parse_pack_dir

SHARE_ALIKE = Settings(data=DataSettings(share_alike=True))  # the -sa- packs are opted into


def _built():
    """The name of every pack built in the packs' directory with layers of its own: not the names
    packs, which have none, nor world-admin, the world pack's own features again."""
    names = set()
    for root in packs_dirs():
        for p in root.glob("*"):
            parsed = parse_pack_dir(p.name.removesuffix(".pw")) if p.suffix == ".pw" or p.is_dir() else None
            if (
                parsed
                and "-names-" not in parsed[0]
                and not f"{parsed[0]}-".startswith(quality.DERIVED_PACKS)
            ):
                names.add(parsed[0])
    return sorted(names)


@cache
def _excuses():
    gaps = datasets.root().parent
    return quality.load_excuses(gaps) if (gaps / quality.KNOWN_GAPS).is_file() else {}


def _no_unexcused(findings):
    """Every finding is excused. An id with space around it is placewise-data#26's and marks the
    test xfail until known-gaps.json lists it; any other finding fails it."""
    left = quality.unlisted(findings, _excuses())[0]
    wrong = [f"{f.key}: {f.text}" for f in left if f.key == f.key.strip()]
    assert wrong == []
    if left:
        pytest.xfail(f"placewise-data#26: {len(left)} ids with space around them, such as {left[0].key!r}")


@lru_cache(maxsize=2)  # each Geocoder maps its packs: keep few open (e2e_kit.geocoder)
def _geocoder(name):
    from placewise.engine import Geocoder

    # usa's postal_cities rows carry their ZIP Code area's id: usa-zip has that place
    names = ("world",) if name == "world" else with_zip(("world", name))
    return Geocoder(packs=require_packs(*names), settings=SHARE_ALIKE)


def _pack(geo, name):
    return next(p for p in geo.packs if p.name == name)


def test_the_pin_area_of_the_report_and_its_neighbours():
    geo = _geocoder("ind")
    assert geo.lookup(18.94, 72.83).postal.id == "pin:400001"  # Mumbai
    for ident in ("pin:400001", "iso:IN-KA"):
        assert geo.get(ident).place.id == ident
    office = _pack(geo, "ind")["post_offices"].column("id")[0]
    assert geo.get(office).place.id == office
    assert "pin:400001" in [e.place.id for e in geo.find("400001", limit=5)]


def test_the_pieces_the_index_leaves_out_answer_get():
    """#61: the postal id a lookup in Gilgit gives in India's view is a piece the search index
    leaves out; get() of it answers it, as the lookup does, and the PIN area with nothing de facto
    in India is found by its id, though not by its code."""
    geo = _geocoder("ind")
    seen = geo.lookup(35.92, 74.31, worldview="IN").postal.id
    assert seen == "pin:194401#india-view"
    assert geo.get(seen).place.id == seen
    assert geo.get("pin:262526").place.kind == "postal_code"


def test_every_pin_area_id_answers_get():
    """Through the public get(), each of the India pack's PIN areas and their pieces."""
    geo = _geocoder("ind")
    found = []
    for ident in _pack(geo, "ind")["pincodes"].column("id").tolist():
        try:
            got = geo.get(ident).place.id
        except KeyError:
            got = None
        if got != ident:
            said = f"answers {got}" if got else "finds nothing"
            found.append(quality.Finding("ids", ident, f"ind/pincodes: get() {said}"))
    _no_unexcused(found)


@pytest.mark.parametrize("name", _built())
def test_every_id_of_every_layer_answers_get(name):
    """quality's `ids` check over one pack's layers, opened with the world pack."""
    geo = _geocoder(name)
    only = SimpleNamespace(packs=[_pack(geo, name)], get=geo.get)
    _no_unexcused(quality_ids.check_ids(only, holds=quality_ids.holds_of(geo)))
