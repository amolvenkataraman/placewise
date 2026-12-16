"""The corpus file: gzip-compressed JSON Lines, byte-for-byte reproducible.

Line 1 is the header: {"golden": FORMAT, "placewise": version, "data_version": ..., "packs": [...],
"sets": {set: queries}, "queries": n, "args": {...}}. Every other line is one query and its answer,
{"q": query, "r": answer}, in a fixed order:

- reverse lookups: q = {"op": "lookup" | "lookup_many", "set": ..., "lat": ..., "lon": ...} plus
  "worldview" or "near": false when asked; r = Result.to_dict() without data_version (it is the
  header's) and without each Place's `names` list (name and name_en stay);
- search: q = {"op": "find" | "suggest", "set": "search", "text": ..., "options": {...}};
  r = [Entity.to_dict(), ...] (places' `names` left out), best first;
- a query that raised: r = {"error": "ExceptionName: message"}.

Keys are sorted, floats written by repr (json's float format), and the gzip header carries no
name or time, so the same answers always make the same bytes (and the same SHA-256).
"""

import gzip
import hashlib
import io
import json

FORMAT = 1


def dumps(value):
    """Canonical JSON: sorted keys, no spaces, floats by repr, non-ASCII kept."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=True)


def query_key(query):
    return dumps(query)


class Writer:
    """Write a corpus: the header, then each record's line (`write_line` takes lines already made
    by `record_line`, as the workers return them)."""

    def __init__(self, path, header):
        self._raw = open(path, "wb")  # noqa: SIM115 - closed in close()
        self._gz = gzip.GzipFile(filename="", mode="wb", fileobj=self._raw, mtime=0, compresslevel=6)
        self._text = io.TextIOWrapper(self._gz, encoding="utf-8", newline="\n")
        self._text.write(dumps({"golden": FORMAT, **header}) + "\n")

    def write_line(self, line):
        self._text.write(line + "\n")

    def close(self):
        self._text.close()
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def record_line(query, answer):
    return dumps({"q": query, "r": answer})


def read(path):
    """(header, iterator of (query, answer)) for a corpus file."""
    stream = gzip.open(path, "rt", encoding="utf-8")  # noqa: SIM115 - closed by the records iterator
    header = json.loads(stream.readline())
    if header.get("golden") != FORMAT:
        stream.close()
        raise ValueError(f"{path}: not a golden corpus of format {FORMAT}")

    def records():
        with stream:
            for line in stream:
                item = json.loads(line)
                yield item["q"], item["r"]

    return header, records()


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
