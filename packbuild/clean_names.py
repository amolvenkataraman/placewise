"""A source's name as it is written, or "" where the source only fills the field.

- `repaired`: UTF-8 that somebody read as Latin-1 or Windows-1252 and saved again, once or twice
  ("dellÃ¢Â€Â™Alta" for "dell’Alta", in the EEA's parks), read back. "DHANBADÃ¡" is India Post's "DHANBAD"
  and a no-break space of the old DOS code pages, where 0xA0 is á.
- `real`: Uruguay's 203 municipios are "n.a349" and the like in OCHA's file, fourteen of Egypt's units
  "Zemam Out", three US parks "Tbd": a place without a name, not one called so.

packbuild.quality's `garbled-name` and `placeholder-name` ask the finished packs for what is left."""

import re

from .quality_placeholder import PLACEHOLDER

_TWICE = re.compile(r"[\u00c2-\u00f4][\u0080-\u00bf\u20ac\u2122\u0152-\u0178\u02c6-\u02dc\u2013-\u203a]")
_DOS_SPACE = re.compile(r"(?<=[A-Z]{2})á+$")  # after capitals alone; no name in capitals ends in á


def repaired(text):
    """`text` with doubly encoded letters read back; `text` itself where it isn't such."""
    out = text
    for _ in range(3):
        if not _TWICE.search(out):
            break
        for encoding in ("latin-1", "cp1252"):
            try:
                out = out.encode(encoding).decode("utf-8")
                break
            except UnicodeError:
                continue
        else:
            break
    return text if out == text else _DOS_SPACE.sub("", out).strip()


def real(text):
    """`text` repaired and stripped, "" for a source's word for "no name"."""
    text = repaired((text or "").strip())
    return "" if PLACEHOLDER.fullmatch(text) else text
