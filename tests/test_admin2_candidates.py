"""packbuild.admin2.candidates: COD-AB's per-country class and the choice of a source per country
(placewise-data#9)."""

from packbuild.admin2 import candidates as cand
from placewise import attribution
from placewise.constants import licences


def test_codab_upstreams_are_classed_by_the_licence_gate():
    assert cand.codab_class("Bangladesh Bureau of Statistics (BBS)") == cand.CODAB
    assert cand.codab_class("GADM") == cand.REFUSED
    assert cand.codab_class("UN SALB") == cand.REFUSED
    assert cand.codab_class("Second Administrative Level Boundaries (SALB) Project") == cand.REFUSED
    assert cand.codab_class("CAPMAS; SALB") == cand.REFUSED
    assert cand.codab_class("OpenStreetMap") == cand.REFUSED
    assert cand.codab_class("geoBoundaries (OpenStreetMap contributors); OCHA ROMENA") == cand.REFUSED
    assert cand.codab_class("HDX COD-AB (OCHA)") == cand.BLOCKED
    # FAO's unattested contributions: the four the maintainer signed off (2026-12-16) ship
    for alpha3 in ("CHN", "CUB", "MAR", "TJK"):
        assert cand.codab_class("HDX COD-AB (OCHA)", alpha3) == cand.CODAB
    for alpha3 in ("GHA", "JPN", "UZB"):
        assert cand.codab_class("HDX COD-AB (OCHA)", alpha3) == cand.BLOCKED
    assert cand.codab_class("GADM", "CHN") == cand.REFUSED
    assert cand.codab_class("") == cand.CODAB


def test_a_country_takes_the_first_class_it_has():
    fao = "HDX COD-AB (OCHA)"
    codab = {
        "DEU": (cand.CODAB, "x"),
        "EGY": (cand.REFUSED, "SALB"),
        "CHN": (cand.BLOCKED, fao),
        "GHA": (cand.BLOCKED, fao),
        "BGD": (cand.CODAB, "BBS"),
    }
    m = cand.members(codab)
    assert cand.choose("DEU", m) == (cand.NATIONAL, "bkg-vg250")
    assert cand.choose("IND", m) == (cand.NATIONAL, "indiapost-pincode-directory")
    assert cand.choose("BGD", m) == (cand.CODAB, "ocha-cod-ab")
    assert cand.choose("EGY", m) == (cand.GEOBOUNDARIES, "geoboundaries-igo")
    assert cand.choose("GHA", m) == (cand.GEOBOUNDARIES, "geoboundaries")
    assert cand.choose("CHN", m) == (cand.BLOCKED, "ocha-cod-ab")
    assert cand.choose("RUS", m) == (None, None)
    assert "geoboundaries-chn" in m[cand.REFUSED].values()


def test_every_candidate_source_is_registered_under_the_licence_named():
    sources = attribution.load_sources()
    layers = (*cand.NATIONAL_LAYERS, *cand.GEOBOUNDARIES_LAYERS, *cand.REFUSED_LAYERS)
    for layer in layers:
        assert layer.download in sources[layer.source].downloads, (layer.source, layer.download)
    for source, licence in cand.SOURCE_LICENCES.items():
        assert sources[source].licence == licence, source
        assert licences.LICENCES[licence].accepted
