"""parse_location and parse_address: the entry points."""

import functools

from placewise.constants import countries
from placewise.constants._keys import key
from placewise.constants.location_text import ADDRESS_KEYS
from placewise.constants.work_modes import MODES

from .. import metros as _metros
from .group import _consistent, _group
from .model import ParsedLocation
from .modes import _work_modes
from .patterns import ANY_POSTAL_CODE, DASHES, LEVEL1, LEVEL2, MORE, POSTAL_CODES, SPACES
from .readings import _Reading
from .resolve import _embedded, _resolve
from .tokenize import _protected_and, _split, _Text, _Token, _tokens


def _contexts(context):
    if context is None:
        return frozenset()
    if isinstance(context, str):
        context = [context]
    out = set()
    for c in context:
        code = countries.lookup(c)
        if code is None:
            raise ValueError(f"unknown context country {c!r}")
        out.add(code)
    return frozenset(out)


def _key(part):
    """What makes two parts the same place."""
    return (
        _metros.key(part.city) if part.city else None,
        part.admin1_code,
        part.country_iso2,
        part.region if not part.city else None,
    )


def _subdivision_code(toks, gazetteer):
    """ "Ulm, BW, DE": in a city, a code and a country code, a code that can't be a subdivision of
    that country here (BW reads as Botswana) is one this module has no table for. A gazetteer with
    `admin1_name` says whether the country has it (DE-BW, Baden-Württemberg). One it hasn't that
    reads as a US state or Canadian province ("Budapest, OR, HU") is set aside as text that named
    no place; the country code at the end decides."""
    places = [t for t in toks if t.kind != "junk"]
    if len(places) < 3:
        return
    city, code, country = places[-3:]
    if city.kind not in ("city", "alias") or code.kind not in ("region", "alias") or country.kind != "region":
        return
    if not (code.readings and _short_code(code) and _short_code(country)):
        return
    nations = [r.country for r in country.readings if r.admin1 is None and not r.india_code]
    if not nations or _consistent([code.readings, country.readings], True):
        return
    nation, sub = nations[0], key(code.text).upper()
    lookup = getattr(gazetteer, "admin1_name", None)
    if lookup is not None and lookup(nation, sub):
        code.kind, code.readings = "region", (_Reading(nation, sub),)
    elif any(r.admin1 and not r.india_code for r in code.readings):
        code.kind, code.readings = "junk", ()
    else:
        return
    country.readings = tuple(r for r in country.readings if r.country == nation and r.admin1 is None)


def _subdivision_name(toks, gazetteer, ctx):
    """ "Sydney, NSW, AU", "Shenzhen, Guangdong Province, CN", "Queensland, Australia", "Cape Town,
    Western Cape": a name in a country this module has no table for, read as a city, that the
    gazetteer (`admin1_named`) knows as the country's subdivision. A name that is also a city stays
    the city unless it follows a city inside it ("Hamburg, Berlin" is two cities; "Madrid, ES" is
    the city). The country is the one written first or last, the context, or the city's before it."""
    named = getattr(gazetteer, "admin1_named", None)
    places = [t for t in toks if t.kind != "junk"]
    if named is None or not places:
        return
    nation = country_tok = None
    for t in (places[-1], places[0]):
        if found := _nations(t):
            nation, country_tok = found[0], t
            break
    if nation is None and len(ctx) == 1:
        nation = next(iter(ctx))
    if nation in countries.SUBREGIONS:  # the tables here read those
        return
    converted, i = False, 0
    while i < len(places):
        tok, before = places[i], places[i - 1] if i else None
        nxt = places[i + 1] if i + 1 < len(places) else None
        i += 1
        if tok.kind != "city" or key(tok.text).endswith(" city"):  # "Taipei City" is the city
            continue
        here = nation or _country_of(before, gazetteer)
        if here is None or here in countries.SUBREGIONS:
            continue
        if (
            nxt is not None
            and here in _nations(nxt)
            and nxt.start - tok.end == 1
            and (code := named(here, f"{tok.text} {nxt.text}"))
        ):
            # "Western Australia" read as the city "Western" in Australia
            tok.text, tok.end = f"{tok.text} {nxt.text}", nxt.end
            toks.remove(nxt)
            places.remove(nxt)
            country_tok = None if nxt is country_tok else country_tok
        elif not (code := named(here, tok.text)) or (
            gazetteer.match(tok.text, here, None) is not None and not _inside(before, here, code, gazetteer)
        ):
            continue
        tok.kind, tok.readings = "region", (_Reading(here, code, by_name=len(key(tok.text)) > 3),)
        converted = converted or here == nation
    if converted and country_tok is not None:
        country_tok.readings = tuple(
            r for r in country_tok.readings if r.country == nation and r.admin1 is None
        )


def _nations(tok):
    """The countries a region token can be."""
    if tok.kind != "region":
        return []
    return [r.country for r in tok.readings if r.admin1 is None and not r.india_code]


def _city_name(tok):
    if tok is None or tok.kind not in ("city", "alias"):
        return None
    return tok.alias.city if tok.kind == "alias" else tok.text


def _country_of(tok, gazetteer):
    """The country of the city `tok` names, as the gazetteer places it, or None."""
    name = _city_name(tok)
    place = gazetteer.match(name, None, None) if name else None
    return (place.codes or {}).get("iso2") if place is not None else None


def _inside(tok, country, code, gazetteer):
    """Is the city `tok` names in that subdivision?"""
    name = _city_name(tok)
    return name is not None and gazetteer.match(name, country, code) is not None


def _short_code(tok):
    letters = key(tok.text)
    return tok.upper and 2 <= len(letters) <= 3 and letters.isalpha()


def parse_location(text, gazetteer=None, *, context=None):
    """Read a location string into a ParsedLocation.

    `gazetteer`: any object with `.match(city, country_iso2, admin1_code) -> Place | None`; when
    given, cities are checked against it. `context`: the country (or countries) the string most
    likely refers to, as a caller reading Canadian listings knows: it settles "London", "Georgia"
    and "Smallville, CA". When it's left out, places in the same string that are certain set it.
    """
    raw = text or ""
    ctx = _contexts(context)
    if gazetteer is None and type(raw) is str:  # the answer is immutable, so repeats share it
        return _parse_cached(raw, ctx)
    return _parse(raw, gazetteer, ctx)


# listings repeat the same few location strings; answers without a gazetteer are kept for them
_RESULT_CACHE = 1 << 14


@functools.lru_cache(maxsize=_RESULT_CACHE)
def _parse_cached(raw, ctx):
    return _parse(raw, None, ctx)


def _parse(raw, gazetteer, ctx):
    work = _Text(raw.translate(DASHES).translate(SPACES))
    multiple = False
    for m in MORE.finditer(work.get(0, len(raw))):
        multiple = True
        work.blank(m.start(), m.end())
    if not ANY_POSTAL_CODE.hopeless(work.text):
        for pattern in POSTAL_CODES:
            for m in pattern.finditer(work.get(0, len(raw))):
                work.blank(m.start(), m.end())

    modes, unparsed = set(), []
    segments = _split(work, 0, len(raw), LEVEL1)
    separators = set(LEVEL1.findall(work.get(0, len(raw))))
    seg_groups = []  # per segment: list of (group, piece_is_remote)
    for s, e in segments:
        found, remote_spans = _work_modes(work, s, e)
        modes |= found
        pieces = []
        for ps, pe in _split(work, s, e, LEVEL2, keep=_protected_and):
            is_remote = any(rs < pe and re_ > ps for rs, re_ in remote_spans)
            toks, leftovers = _tokens(work, ps, pe)
            _subdivision_code(toks, gazetteer)
            _subdivision_name(toks, gazetteer, ctx)
            unparsed.extend(leftovers)
            pieces.append((toks, is_remote))
        seg_groups.append(pieces)

    # "US | Massachusetts | Boston": one place written with bars
    if separators == {"|"} and len(seg_groups) > 1 and all(len(p) == 1 for p in seg_groups):
        toks = [t for p in seg_groups for t in p[0][0]]
        if all(len([t for t in p[0][0] if t.kind != "junk"]) == 1 for p in seg_groups):
            places = [t for t in toks if t.kind != "junk"]
            if places[0].kind == "region" and places[-1].kind in ("city", "alias"):
                toks.reverse()
            if len(_group(toks)) == 1:
                seg_groups = [[(toks, any(p[0][1] for p in seg_groups))]]

    # group tokens into places; remote country-only places pass their flag to their siblings
    groups, scope_macros = [], []
    for pieces in seg_groups:
        seg = []
        for toks, is_remote in pieces:
            piece_groups = _group(toks)
            for g in piece_groups:
                g.remote = is_remote
            seg.append((piece_groups, is_remote))
        country_only = [all(not g.city and not g.metro for g in pg) for pg, _ in seg]
        if any(r and co for (_, r), co in zip(seg, country_only, strict=True)):
            for (pg, _), co in zip(seg, country_only, strict=True):
                if co:
                    for g in pg:
                        g.remote = True
        for pg, _ in seg:
            groups.extend(pg)

    resolved = []
    for g in groups:
        if g.city is not None and g.city.kind == "macro":
            if g.remote:
                if g.city.macro.members is not None:
                    scope_macros.append(g.city.macro.name)
            else:
                unparsed.append(g.city.text)
            unparsed.extend(t.text for t in g.junk)
            continue
        hit = _embedded(g, gazetteer) if gazetteer is not None else None
        if hit is not None:
            tok, name = hit
            g.junk.remove(tok)
            g.city = _Token(name, tok.start, tok.end, "city")
        unparsed.extend(t.text for t in g.junk)
        resolved.append(g)

    def resolve_all(context):
        return [p for g in resolved if (p := _resolve(g, context, gazetteer)) is not None]

    parts = resolve_all(ctx)
    if not ctx:
        certain = {
            p.country_iso2 for p in parts if p.country_iso2 and not p.alternatives and p.confidence >= 0.9
        }
        if len(certain) == 1 and any(p.alternatives for p in parts):
            # a new reading that only repeats another part is kept as written: "Ontario, CAN;
            # Ontario, CA" is the province and the city in California
            taken = {_key(p) for p in parts}
            parts = [
                p if not p.alternatives or (_key(q) != _key(p) and _key(q) in taken) else q
                for p, q in zip(parts, resolve_all(frozenset(certain)), strict=True)
            ]

    # one place given twice is one part
    unique, seen = [], {}
    for p in parts:
        k = _key(p)
        if k in seen:
            continue
        seen[k] = p
        unique.append(p)

    scope = []
    for p in unique:
        if p.remote and p.country_iso2:
            scope.append(p.iso_3166_2 or p.country_iso2)
    scope.extend(scope_macros)
    work_modes = tuple(m for m in MODES if m in modes)
    return ParsedLocation(
        raw=raw,
        parts=tuple(unique),
        work_mode=work_modes[0] if work_modes else None,
        work_modes=work_modes,
        remote_scope=tuple(dict.fromkeys(scope)),
        multiple=multiple or len(unique) > 1,
        unparsed=tuple(u for u in dict.fromkeys(unparsed) if u),
    )


def parse_address(address, *, remote=False, gazetteer=None, context=None):
    """Read a structured address: JSON-LD PostalAddress (addressLocality, addressRegion,
    addressCountry, which may be {"name": ...}) or plain city / state / stateCode / country /
    countryCode keys. `remote=True` reads it as the place a remote listing is limited to."""
    values = []
    for keys in ADDRESS_KEYS:
        value = next((address[k] for k in keys if address.get(k)), None)
        if isinstance(value, dict):
            value = value.get("name")
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
    text = ", ".join(values)
    if remote:
        text = f"Remote, {text}" if text else "Remote"
    return parse_location(text, gazetteer, context=context)
