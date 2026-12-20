"""Search ranking over every pack in $E2E_PACKS_DIR, names packs and admin 2 packs included
(docs/search.md, "Every name"; docs/deviations.md): a name in a language outside the query's
ranks below the places' own names and names in the user's languages, however short the prefix;
and the type-ahead answers the admin 2 packs changed stay as decided.

Skipped unless the directory holds what each test reads: names packs with search indexes, or
admin 2 packs (OCHA COD-AB units)."""

from functools import lru_cache

import pytest
from e2e_kit import english, packs_dirs


@lru_cache(maxsize=1)
def _all():
    from placewise.engine import Geocoder
    from placewise.packs import open_pack
    from placewise.tools.golden.run import pack_dirs

    try:
        paths = pack_dirs(packs_dirs()[0])
    except (FileNotFoundError, OSError):
        pytest.skip(f"no world pack in {packs_dirs()[0]}")
    packs = [open_pack(p) for p in paths]
    return Geocoder(packs=paths, settings=english()), packs


def _geo(need):
    geo, packs = _all()
    if not any(need(p) for p in packs):
        pytest.skip(f"no pack in {packs_dirs()[0]} has what this test reads")
    return geo


def _names_packs(language=None):
    """Packs with an attached search index of names (of `language`, when given)."""
    return lambda p: (
        p.manifest.get("kind") == "names"
        and p.names is not None
        and (language is None or language in p.manifest.get("languages", {}))
    )


def _admin2(p):
    return "ocha-cod-ab" in p.manifest.get("sources", ())


def _ids(found, n):
    return [e.place.id for e in found[:n]]


def test_a_long_tail_language_never_beats_a_place_by_its_own_name():
    geo = _geo(_names_packs())
    # "Poo": the United States by its Vai name was the first answer with every names pack open
    assert "iso:US" not in _ids(geo.find("Poo", prefix=True, limit=5), 5)
    assert _ids(geo.find("Ber", prefix=True), 1) == ["geonames:2950159"]  # Berlin
    aust = _ids(geo.find("Aust", prefix=True), 3)
    assert aust[0] == "iso:AT" and "iso:AU" in aust  # Austria by "Austria", then Australia


def test_a_wanted_language_counts_as_the_places_own():
    geo = _geo(_names_packs("vai"))
    assert _ids(geo.find("Poo", prefix=True, languages=["vai"]), 1) == ["iso:US"]
    geo = _geo(_names_packs("fr"))
    assert _ids(geo.find("Londres", languages=["fr"]), 1) == ["geonames:2643743"]  # London
    assert _ids(geo.find("Londres"), 1) == ["geonames:3846616"]  # Londres, Argentina


# the 18 type-ahead answers the admin 2 packs of #25 changed, and "Gan", as decided (docs/deviations.md,
# "Names in local languages (#14)"); five as data 2026.12 answers them (there too, "Cities of a
# merged territory ...")
ADMIN2_PREFIXES = [
    ("Vis", {}, "wikidata:Q203767"),
    ("Sant", {}, "geonames:3871336"),  # Santiago, the bigger city, not San Miguel de Tucumán (SANT)
    ("Reg", {}, "geonames:2523630"),
    ("Rai", {}, "geonames:3374333"),
    ("Aur", {}, "geonames:3036016"),
    ("Aura", {}, "wikidata:Q774178"),
    ("Gran", {}, "wikidata:Q159085"),
    ("Gol", {}, "wikidata:Q1512159"),
    ("O'", {}, "wikidata:Q3032072"),  # O'Hare, the station
    ("O'H", {}, "wikidata:Q3032072"),
    ("Mad", {}, "geonames:3117735"),
    ("Ber", {}, "geonames:2950159"),  # Berlin, not Bermuda after Ber in Mali
    ("Sil", {}, "wikidata:Q1340405"),
    ("Time", {}, "geonames:3134628"),  # an exact name before a prefix
    ("Sec", {}, "codab:SVN.048.083"),
    ("Hobo", {}, "geonames:3680854"),
    ("Bengalo", {}, "geonames:1277333"),  # Bengaluru, not Bongalo in Saint Lucia
    ("E", {"kinds": "county"}, "codab:ZAF.007.003"),  # Ekurhuleni, 3.8 million people
    ("Gan", {}, "iso:CN-GS"),  # Gansu, 25 million people; the town of Gan and its airport (GAN) follow
]


@pytest.mark.parametrize(
    ("text", "options", "first"), ADMIN2_PREFIXES, ids=[c[0] + str(c[1]) for c in ADMIN2_PREFIXES]
)
def test_admin2_prefixes(text, options, first):
    geo = _geo(_admin2)
    assert _ids(geo.find(text, prefix=True, **options), 1) == [first]
