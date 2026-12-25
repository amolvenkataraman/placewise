"""Names read in the wrong encoding: UTF-8 taken for Latin-1 or Windows-1252, once or twice, so that
"dell’Alta" becomes "dellâ€™Alta". The EEA's file has a few Italian ones. `repair` undoes it where the
bytes say what was meant; packbuild.quality's `garbled` check finds what is left in a release.
"""

import re

_RUN = re.compile(r"[^\x00-\x7f]+")
_TWICE_A_GRAVE = "\u00c3\u0192\u00c2 "  # "à " garbled twice, its no-break space since made a plain one


def repair(text):
    """`text` with every garbled run of characters read again as UTF-8; the rest as it is."""
    text = text.replace(_TWICE_A_GRAVE, "à ")
    while (again := _RUN.sub(_reread, text)) != text:
        text = again
    return text


def _reread(match):
    run = match[0]
    try:
        return b"".join(c.encode("latin-1" if ord(c) < 256 else "cp1252") for c in run).decode()
    except UnicodeError:
        return run


def check_garbled(geo):
    """packbuild.quality's `garbled`: no name or alias of any layer is one `repair` would change."""
    from .quality import Finding  # quality runs this check

    out = []
    for pack in geo.packs:
        for layer in pack:
            if "id" not in layer.fields:
                continue
            for field in ("name", "aliases"):
                if field not in layer.fields:
                    continue
                for i, text in enumerate(layer.column(field).tolist()):
                    if text and not text.isascii() and (right := repair(text)) != text:
                        ident, where = layer.column("id")[i], f"{pack.name}/{layer.name}"
                        out.append(Finding("garbled", ident, f"{where}: {field} {text!r}, not {right!r}"))
    return out
