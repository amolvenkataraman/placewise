"""Wikidata for the names prototype, from QLever's Wikidata endpoint, asking only for what the packs
reference: the items of GeoNames ids and national codes the packs store (lookups), then the names
of every linked item (labels, aliases, official names P1448, native labels P1705 and short names
P1813, in every language).

Each request names its keys one by one (a VALUES list), so the answer holds the packs' items and
nothing else. Batches of BATCH keys are POSTed in turn (one request at a time, a pause between, a
descriptive User-Agent, Retry-After honoured) and each TSV answer is kept verbatim as one page of
an input of kind "pages" (packbuild.archive), one folder per lookup:

    <archive>/wikidata/<retrieved>/names_labels/<folder>/ids.txt         the keys asked, one per line
    <archive>/wikidata/<retrieved>/names_labels/<folder>/page-NNNN.tsv   the answer to batch NNNN
    <archive>/wikidata/<retrieved>/names_labels/<folder>.json            sidecar; sha256 over the pages

Folders: `geonames` (keys: GeoNames ids; rows gn, qid), `codes` (keys "<property> <code>": US
county FIPS P882, India's LGD district P12746, state P12747 and local body P6425 codes; rows
property, code, qid), `labels` (keys: Q-ids; rows qid, kind, name), `labels-more` (the same, for
the linked items an archived `labels` folder lacks: links added since it was fetched, such as the
ocean halves' own items), `nearby` (keys: names as
"<text>@<Wikidata language>"; rows name, qid, point, countries, classes, English and `mul`
labels: the items with coordinates carrying that name as a label, alias, official name P1448,
name P2561 or native label P1705; packbuild.localnames.english.nearby) and `classes` (keys: root
classes; rows root, class: every subclass, P279*). The sidecar's `fetch`
recipe ({"method": "wikidata-values", "folder": ...}) lets `python -m packbuild.sources fetch
wikidata` ask again for the same keys (from the newest archived ids.txt).
"""

import hashlib
import logging
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ... import archive
from ...sources import url

log = logging.getLogger(__name__)
SOURCE, DOWNLOAD = "wikidata", "names_labels"
LABELS, GEONAMES, CODES = "labels", "geonames", "codes"
LABELS_MORE = "labels-more"
NEARBY, CLASSES = "nearby", "classes"
METHOD = "wikidata-values"
BATCH = 2000
PAUSE_S = 1.0
USER_AGENT = (
    "placewise-packbuild/0.3 (offline geocoder data build; https://github.com/amolvenkataraman/placewise)"
)
KINDS = ("label", "alias", "official", "native", "short")
CODE_PROPERTIES = {
    "fips_county": "P882",
    "lgd_district": "P12746",
    "lgd_state": "P12747",
    "lgd_local": "P6425",
}

_PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
"""
LABELS_QUERY = (
    _PREFIXES
    + """SELECT ?q ?kind ?name WHERE {
  VALUES ?item { %s }
  { ?item rdfs:label ?name BIND("label" AS ?kind) }
  UNION { ?item skos:altLabel ?name BIND("alias" AS ?kind) }
  UNION { ?item wdt:P1448 ?name BIND("official" AS ?kind) }
  UNION { ?item wdt:P1705 ?name BIND("native" AS ?kind) }
  UNION { ?item wdt:P1813 ?name BIND("short" AS ?kind) }
  BIND(STRAFTER(STR(?item), "entity/") AS ?q)
}"""
)
GEONAMES_QUERY = (
    _PREFIXES
    + """SELECT ?gn ?q WHERE {
  VALUES ?gn { %s }
  ?item wdt:P1566 ?gn .
  BIND(STRAFTER(STR(?item), "entity/") AS ?q)
}"""
)
CODES_QUERY = (
    _PREFIXES
    + """SELECT ?p ?code ?q WHERE {
  VALUES ?code { %s }
  ?item wdt:%s ?code .
  BIND("%s" AS ?p)
  BIND(STRAFTER(STR(?item), "entity/") AS ?q)
}"""
)


NEARBY_QUERY = (
    _PREFIXES
    + """SELECT ?name ?q (SAMPLE(?coord) AS ?point) (GROUP_CONCAT(DISTINCT ?cc; separator=" ") AS ?ccs)
  (GROUP_CONCAT(DISTINCT ?k; separator=" ") AS ?classes) (SAMPLE(?en) AS ?label_en)
  (SAMPLE(?mul) AS ?label_mul) WHERE {
  VALUES ?name { %s }
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name } UNION { ?item wdt:P1448 ?name }
  UNION { ?item wdt:P2561 ?name } UNION { ?item wdt:P1705 ?name }
  ?item wdt:P625 ?coord .
  OPTIONAL { ?item wdt:P17/wdt:P297 ?cc }
  OPTIONAL { ?item wdt:P31 ?cl BIND(STRAFTER(STR(?cl), "entity/") AS ?k) }
  OPTIONAL { ?item rdfs:label ?en FILTER(LANG(?en) = "en") }
  OPTIONAL { ?item rdfs:label ?mul FILTER(LANG(?mul) = "mul") }
  BIND(STRAFTER(STR(?item), "entity/") AS ?q)
} GROUP BY ?name ?q"""
)
CLASSES_QUERY = (
    _PREFIXES
    + """SELECT ?root ?c WHERE {
  VALUES ?r { %s }
  ?class wdt:P279* ?r .
  BIND(STRAFTER(STR(?r), "entity/") AS ?root)
  BIND(STRAFTER(STR(?class), "entity/") AS ?c)
}"""
)


def literal(key):
    """The SPARQL literal of a `nearby` key "<text>@<language>"."""
    text, lang = key.rsplit("@", 1)
    return _quoted([text]) + "@" + lang


def _quoted(values):
    return " ".join('"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"' for v in values)


def queries(folder, keys, batch=BATCH):
    """[(query text)] for the keys of a folder, in batches."""
    out = []
    if folder in (LABELS, LABELS_MORE):
        for s in range(0, len(keys), batch):
            out.append(LABELS_QUERY % " ".join(f"wd:{q}" for q in keys[s : s + batch]))
    elif folder == GEONAMES:
        for s in range(0, len(keys), batch):
            out.append(GEONAMES_QUERY % _quoted(keys[s : s + batch]))
    elif folder == NEARBY:
        for s in range(0, len(keys), batch):
            out.append(NEARBY_QUERY % " ".join(literal(k) for k in keys[s : s + batch]))
    elif folder == CLASSES:
        out.append(CLASSES_QUERY % " ".join(f"wd:{q}" for q in keys))
    elif folder == CODES:
        by_prop = {}
        for k in keys:
            prop, code = k.split(" ", 1)
            by_prop.setdefault(prop, []).append(code)
        for prop in sorted(by_prop):
            codes = by_prop[prop]
            for s in range(0, len(codes), batch):
                out.append(CODES_QUERY % (_quoted(codes[s : s + batch]), prop, prop))
    else:
        raise ValueError(f"no Wikidata lookup {folder!r}")
    return out


def _sort_key(folder):
    if folder in (LABELS, LABELS_MORE, CLASSES):
        return lambda q: int(q[1:])
    if folder == GEONAMES:
        return lambda g: int(g)
    return lambda k: k


class ThrottledError(RuntimeError):
    """QLever keeps refusing (HTTP 429, or a Retry-After longer than `MAX_WAIT_S`): stop, keep the
    pages fetched so far, and run again later."""


MAX_WAIT_S = 900.0  # a longer Retry-After stops the run (it resumes where it stopped)


def _post(endpoint, text, timeout=600, tries=6, max_wait=MAX_WAIT_S):
    """QLever's answer to `text`. Retries a busy endpoint, waiting as its Retry-After says (else
    10 s, doubling); raises ThrottledError when it asks for more than `max_wait` or the tries run out
    on 429s."""
    data = urllib.parse.urlencode({"query": text}).encode()
    delay = 10.0
    for attempt in range(tries):
        request = urllib.request.Request(
            endpoint,
            data=data,
            headers={"User-Agent": USER_AGENT, "Accept": "text/tab-separated-values"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as err:
            if err.code not in (429, 500, 502, 503, 504):
                raise
            wait = max(_retry_after(err.headers.get("Retry-After")) or 0.0, delay)
            if err.code == 429 and (attempt == tries - 1 or wait > max_wait):
                raise ThrottledError(f"QLever: HTTP 429, retry after {wait:.0f} s") from err
            if attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries - 1:
                raise
            wait = delay
        log.info("QLever busy; retrying in %.0f s", wait)
        time.sleep(wait)
        delay *= 2
    raise RuntimeError("unreachable")


def _retry_after(value):
    """Seconds from a Retry-After header (seconds or an HTTP date); None without one."""
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        from email.utils import parsedate_to_datetime

        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError):
            return None


def partial_folder(located, ids, batch):
    """Where a lookup's pages gather until it is complete: beside the dated copies, named by the
    lookup and a digest of its keys and batch size, so a run asking the same keys (on any day)
    resumes it."""
    digest = hashlib.sha256(f"{batch}\n{ids}".encode()).hexdigest()[:16]
    name = f"{located.file.replace('/', '__')}-{digest}"
    return Path(archive.root()) / located.source / ".partial" / name


def fetch(folder, keys, refresh=False, batch=BATCH, pause=PAUSE_S):
    """The archived page folder answering `keys` for lookup `folder`, fetched now unless an
    archived copy exists (or with `refresh`). One request at a time, `pause` seconds apart; each
    page is kept as it arrives, so a run that stops (ThrottledError, an error, an interrupt) resumes
    where it stopped, asking only for the pages missing."""
    endpoint = url(SOURCE, DOWNLOAD)
    keys = sorted(set(keys), key=_sort_key(folder))
    found, parent, located = archive.page_folder(endpoint, folder, SOURCE, refresh)
    if found is not None:
        return found
    ids = "".join(f"{k}\n" for k in keys)
    tmp = partial_folder(located, ids, batch)
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "ids.txt").write_text(ids, encoding="utf-8")
    texts = queries(folder, keys, batch)
    for n, text in enumerate(texts):
        page = tmp / f"page-{n:04d}.tsv"
        if page.exists():
            continue
        body = _post(endpoint, text)
        part = page.with_suffix(".part")
        part.write_bytes(body)
        part.rename(page)
        log.info("wikidata %s: batch %d of %d (%d bytes)", folder, n + 1, len(texts), len(body))
        time.sleep(pause)
    for part in tmp.glob("*.part"):
        part.unlink()
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / folder
    if target.exists():
        archive._writable(target)
        shutil.rmtree(target)
    shutil.move(str(tmp), target)
    sha, size = archive.digest(target)
    meta = {
        "url": endpoint, "sha256": sha, "size": size, "retrieved": archive.today(),
        "fetch": {"method": METHOD, "folder": folder, "batch": batch, "keys": "ids.txt"},
    }  # fmt: skip
    archive.annotate(target, located, meta)
    return target


def refetch(entry, root):
    """`python -m packbuild.sources fetch wikidata`: ask again for the keys of the newest archived
    copy of this input."""
    recipe = entry.get("fetch") or {}
    have = archive.copies(root, entry["source"], entry["file"])
    if not have:
        raise ValueError(
            f"{entry['file']}: no archived copy to take the keys from "
            "(python -m packbuild.localnames wikidata)"
        )
    keys = (have[max(have)] / "ids.txt").read_text(encoding="utf-8").splitlines()
    return fetch(recipe["folder"], [k for k in keys if k], refresh=True, batch=recipe.get("batch", BATCH))


def locked(folder):
    """The locked page folder of a lookup (packbuild.localnames.sources.inputs)."""
    from . import inputs

    return inputs.path(SOURCE, DOWNLOAD, folder)


def rows(folder):
    """Yield the rows (lists of str, literals unquoted) of every page of a page folder; a labels
    row's name is (text, language)."""
    for page in sorted(Path(folder).glob("page-*.tsv")):
        with page.open(encoding="utf-8") as f:
            next(f, None)  # header
            for line in f:
                parts = line.rstrip("\n").split("\t")
                yield [_unquote(p) for p in parts[:-1]] + [parts[-1]]


def asked(folder):
    """The keys a page folder was fetched for (its ids.txt)."""
    return set((Path(folder) / "ids.txt").read_text(encoding="utf-8").split())


def labels():
    """read_labels of the locked `labels` folder, then of `labels-more` where it is locked."""
    from . import inputs

    yield from read_labels(locked(LABELS))
    more = inputs.optional(SOURCE, DOWNLOAD, LABELS_MORE)
    if more is not None:
        yield from read_labels(more)


def read_labels(folder):
    """Yield (qid, kind, language code, name) of a labels folder."""
    for parts in rows(folder):
        if len(parts) != 3:
            continue
        q, kind, literal = parts
        name, lang = parse_literal(literal)
        if name is not None:
            yield q, kind, lang, name


def read_lookup(folder):
    """{key: qid} of a geonames folder (key: gn) or a codes folder (key: "<property> <code>")."""
    out = {}
    for parts in rows(folder):
        parts = [_unquote(p) for p in parts]
        if len(parts) == 2:
            out.setdefault(parts[0], parts[1])
        elif len(parts) == 3:
            out.setdefault(f"{parts[0]} {parts[1]}", parts[2])
    return out


def _unquote(value):
    return value[1:-1] if len(value) >= 2 and value[0] == '"' and value[-1] == '"' else value


_ESCAPES = {"\\t": "\t", "\\n": "\n", "\\r": "\r", '\\"': '"', "\\\\": "\\"}


def parse_literal(literal):
    """("text", "lang") of a TSV literal "text"@lang; (None, None) for anything else."""
    if not literal.startswith('"'):
        return None, None
    at = literal.rfind('"@')
    if at <= 0:
        return None, None
    text = literal[1:at]
    if "\\" in text:
        for k, v in _ESCAPES.items():
            text = text.replace(k, v)
    return text, literal[at + 2 :]


def read_classes(folder):
    """{root: {class}} of a classes folder (each root among its own classes)."""
    out = {}
    for parts in rows(folder):
        root, cls = (_unquote(p) for p in parts[:2])
        out.setdefault(root, {root}).add(cls)
    return out


def read_nearby(folder):
    """Yield (key "<text>@<language>", qid, (lat, lon), {iso2}, {class}, en label, mul label) of a
    nearby folder; labels None when the item has none."""
    for parts in rows(folder):
        if len(parts) != 7:
            continue
        name, q, point, ccs, classes, en, mul = parts
        text, lang = parse_literal(name)
        at = _point(point)
        if text is None or at is None:
            continue
        yield (
            f"{text}@{lang}",
            _unquote(q),
            at,
            set(_unquote(ccs).split()),
            set(_unquote(classes).split()),
            parse_literal(en)[0],
            parse_literal(mul)[0],
        )


def _point(value):
    """(lat, lon) of a WKT "POINT(lon lat)" (possibly typed), None otherwise."""
    value = _unquote(value.split("^^")[0])
    if not value.startswith("POINT(") or not value.endswith(")"):
        return None
    try:
        lon, lat = (float(v) for v in value[6:-1].split())
    except ValueError:
        return None
    return lat, lon
