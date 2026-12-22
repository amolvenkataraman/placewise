"""Check the documentation's links and the headings the code cites: exit 1 if any is broken.

    python3 scripts/check_docs.py                                     # this repository
    python3 scripts/check_docs.py ../placewise-data --with .          # placewise-data, beside it

Four things are checked in every file git tracks (or would track):

1. relative links in Markdown name a file or folder that exists;
2. their `#anchor`, and one within a page, is a heading of that page (as GitHub slugs it) or an
   `<a id>`; absolute links to a checked repository's own files on GitHub are checked the same way;
3. a citation in code, comments, JSON or prose, `docs/naming.md, "Airports"`, names a document that
   exists and one of its headings, the start of one, or a bold term in it (a quotation of seven
   words or more, a sentence in it);
4. in placewise's pages (Markdown, llms.txt), every command that installs a pre-release
   (`pip install ... placewise` with `--pre` or `--find-links`) is the one for the version in
   Cargo.toml, and every link to a release's wheels (`releases/expanded_assets/v...`, in the site's
   pages too) names that version's tag.

A citation of a repository that was not given (placewise-data's `research/...` from here) is left
alone. Standard library only.
"""

import argparse
import json
import re
import subprocess
import sys
from functools import cache
from pathlib import Path
from urllib.parse import unquote

OWNER = "https://github.com/amolvenkataraman/"
# what may cite a document: Markdown and every text source
CITING = frozenset(
    (".md", ".py", ".pyi", ".rs", ".ts", ".mjs", ".js", ".json", ".toml", ".yml", ".yaml", ".sh", ".pkl")
)
# Markdown by another name: llms.txt (llmstxt.org), whose links an LLM follows
MARKDOWN = frozenset(("llms.txt",))
# pages whose install link is a template expression: only the release tag in them is checked
TEMPLATES = frozenset((".astro",))
MAX_BYTES = 4_000_000
# a quotation of this many words is the document's text, not a heading of it
SENTENCE = 7
# copies of another repository's files, and these checks' own broken examples
SKIP = ("tests/service/sandbox/decisions/", "tests/scripts/")

FENCE = re.compile(r"^ {0,3}(```+|~~~+).*?^ {0,3}\1[`~]*[ \t]*$", re.MULTILINE | re.DOTALL)
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
LINK = re.compile(r"\]\(\s*<?([^()\s<>]*(?:\([^()\s]*\)[^()\s<>]*)*)>?(?:\s+\"[^\"]*\")?\s*\)")
REFERENCE = re.compile(r"^ {0,3}\[[^\]]+\]:\s+<?(\S+?)>?(?:\s+\"[^\"]*\")?\s*$", re.MULTILINE)
HTML = re.compile(r"<(?:a|img|source)\b[^>]*?\b(?:href|src|srcset)=\"([^\"]+)\"")
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
ANCHOR = re.compile(r"<a\s+(?:id|name)=\"([^\"]+)\"")
BOLD = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
# a wrapped comment's line break and the marker that opens its next line, or a string's and its quotes
WRAP = re.compile(r"',?\n[ \t]*'|[ \t]*\n[ \t]*(?:(?://[/!]?|#+|\*(?!\*)|>)[ \t]*)?")
DOCUMENT = re.compile(r"(?<![\w/.:-])((?:[\w.-]+/)*[\w.-]+\.md)`?(?:\]\([^)]*\))?")
QUOTED = re.compile(r"(?:[\s,:(]|and\b|'s\b)*\"([^\"]{2,120})\"")
# a pip command's words, up to a code span's end, a quote, a comment or the end of the line
INSTALL = re.compile(r"pip install(?:[ \t]+(?!#)[^\s`'\"]+)*")
# the package itself, perhaps with a version; not an extra of it (`placewise[provenance]`)
PACKAGE = re.compile(r"placewise(?:[=<>!~].*)?")
ASSETS = re.compile(r"releases/expanded_assets/(v[\w.+-]+)")
WORKSPACE = re.compile(r"^\[workspace\.package\][ \t]*\n(.*?)(?=^\[|\Z)", re.MULTILINE | re.DOTALL)
VERSION = re.compile(r"^version\s*=\s*\"([^\"]+)\"", re.MULTILINE)


def files(root):
    """The files git tracks in `root`, with the new ones it does not ignore."""
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
    ).stdout.decode()
    return sorted(root / name for name in set(listed.split("\0")) if name and (root / name).is_file())


def _blank(match):
    return re.sub(r"[^\n]", " ", match[0])


def prose(text):
    """Markdown without its comments and code, which hold no links; every line stays in place."""
    for pattern in (FENCE, COMMENT, CODE):
        text = pattern.sub(_blank, text)
    return text


def plain(heading):
    """A heading or a citation as compared: no Markdown marks, one space between words."""
    heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return " ".join(heading.replace("`", "").replace("*", "").split()).rstrip(".:,").casefold()


def slug(heading):
    """GitHub's anchor of a heading, before the -1, -2 ... of a repeated one."""
    heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).replace("`", "").replace("*", "")
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


@cache
def document(path):
    """A Markdown file's anchors, and the terms a citation may quote: its headings and bold terms."""
    text = path.read_text(encoding="utf-8")
    unfenced = COMMENT.sub(_blank, FENCE.sub(_blank, text))
    headings = HEADING.findall(unfenced)
    anchors, seen = set(ANCHOR.findall(text)), {}
    for heading in headings:
        base = slug(heading)
        anchors.add(f"{base}-{seen[base]}" if base in seen else base)
        seen[base] = seen.get(base, 0) + 1
    return frozenset(anchors), frozenset(map(plain, [*headings, *BOLD.findall(unfenced)]))


def links(text):
    """(line, target) of every link in a Markdown text."""
    text = prose(text)
    for pattern in (LINK, REFERENCE, HTML):
        for match in pattern.finditer(text):
            yield text.count("\n", 0, match.start()) + 1, match[1]


def check_link(target, page, root, others):
    """What is wrong with a link on `page`, or None."""
    path, _, anchor = target.partition("#")
    repository, base = root, page.parent
    if path.startswith(OWNER):
        name, _, rest = path.removeprefix(OWNER).partition("/")
        match = re.match(r"(?:blob|tree)/(?:master|main|HEAD)/?(.*)", rest)
        if name not in others or not match:
            return None
        repository = base = others[name]
        path = match[1] or "."
    elif re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//", path):
        return None
    if path:
        found = (repository / path.lstrip("/") if path.startswith("/") else base / unquote(path)).resolve()
        if not found.is_relative_to(repository.resolve()):
            return f"{target}: outside the repository"
        if not found.exists():
            return f"{target}: no such file"
    else:
        found = page
    if anchor and found.suffix == ".md" and unquote(anchor) not in document(found)[0]:
        return f"{target}: no heading with that anchor"
    return None


def citations(text, suffix):
    """(line, document, [quoted headings]) of every document a source or a page names."""
    if suffix == ".json":
        text = text.replace('\\"', '"').replace("\\n", " ")
    text = WRAP.sub("\n", text)
    for match in DOCUMENT.finditer(text):
        quoted, end = [], match.end()
        # a string that only names the file (`"docs/naming.md", "w"`) is no citation
        while text[end : end + 1] != '"' and (quote := QUOTED.match(text, end)):
            quoted.append(quote[1])
            end = quote.end()
        yield text.count("\n", 0, match.start()) + 1, match[1], quoted


def check_citation(name, quoted, page, others):
    """What is wrong with a citation in `page`, or None. The document is looked up in every
    repository given, then beside the file that cites it."""
    if "/" not in name and not quoted:
        return None
    bases = [*others.values(), page.parent]
    found = [base / name for base in bases if (base / name).is_file()]
    if not found:
        known = "/" in name and any((base / name.split("/")[0]).is_dir() for base in others.values())
        return f"{name}: no such document" if known else None
    for heading in map(plain, quoted):
        if len(heading.split()) >= SENTENCE:
            cited = any(heading in plain(path.read_text(encoding="utf-8")) for path in found)
        else:
            cited = any(term.startswith(heading) for path in found for term in document(path)[1])
        if not cited:
            return f'{name}, "{heading}": no such heading'
    return None


def release(root):
    """The version Cargo.toml gives the workspace at `root`, or None where it gives none."""
    cargo = root / "Cargo.toml"
    section = cargo.is_file() and WORKSPACE.search(cargo.read_text(encoding="utf-8"))
    version = section and VERSION.search(section[1])
    return version[1] if version else None


def install_command(version):
    """The one command the docs give to install `version`: a release candidate's wheels are on its
    GitHub release, not on PyPI; a final version is on PyPI."""
    if "-" not in version:
        return "pip install placewise"
    assets = f"{OWNER}placewise/releases/expanded_assets/v{version}"
    return f"pip install --pre placewise --find-links {assets}"


def check_install(text, command, commands=True):
    """(line, what) of every pre-release install command in a text that is not `command`, and of
    every link to a release's wheels that is not the one in it."""
    tag = command.rpartition("/")[2] if "--find-links" in command else None
    # a wrong command's link to the wheels is said once, with the command
    said = []
    if commands:
        for match in INSTALL.finditer(text):
            words = match[0].split()
            if (
                any(PACKAGE.fullmatch(word) for word in words)
                and ("--pre" in words or "--find-links" in words)
                and " ".join(words) != command
            ):
                said.append(match.span())
                yield text.count("\n", 0, match.start()) + 1, f"`{' '.join(words)}`: install with `{command}`"
    for match in ASSETS.finditer(text):
        if match[1] != tag and not any(start <= match.start() < end for start, end in said):
            wanted = f"the release candidate is {tag}" if tag else "a final version installs from PyPI"
            yield text.count("\n", 0, match.start()) + 1, f"{match[1]}: {wanted}"


def check(root, others):
    """Every problem in the repository at `root`, as `path:line: what`."""
    problems = []
    command = install_command(version) if (version := release(root)) else None
    for path in files(root):
        shown = path.relative_to(root).as_posix()
        markdown = path.suffix == ".md" or path.name in MARKDOWN
        template = path.suffix in TEMPLATES
        if (
            not (markdown or template or path.suffix in CITING)
            or path.stat().st_size > MAX_BYTES
            or shown.startswith(SKIP)
        ):
            continue
        text = path.read_text(encoding="utf-8")
        found = {}
        if markdown:
            for line, target in links(text):
                if what := check_link(target, path, root, others):
                    found.setdefault(line, []).append(what)
        broken_links = frozenset(found)
        for line, name, quoted in citations(text, path.suffix) if not template else ():
            # a broken link's target also reads as a citation: said once
            if line not in broken_links and (what := check_citation(name, quoted, path, others)):
                found.setdefault(line, []).append(what)
        # what a reader follows: the pages, not the code that builds them (this file's own examples)
        installs = (
            check_install(text, command, commands=markdown) if command and (markdown or template) else ()
        )
        for line, what in installs:
            found.setdefault(line, []).append(what)
        problems += [f"{shown}:{line}: {what}" for line in sorted(found) for what in found[line]]
    return problems


def repository_name(root):
    """The repository's name on GitHub: placewise-data holds release.json, placewise does not."""
    release = root / "release.json"
    if release.is_file() and "data_version" in json.loads(release.read_text(encoding="utf-8")):
        return "placewise-data"
    return "placewise"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", default=".", type=Path, help="the repository to check")
    parser.add_argument(
        "--with",
        dest="others",
        action="append",
        default=[],
        type=Path,
        metavar="PATH",
        help="another repository its links and citations may point into (placewise, placewise-data)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    others = {repository_name(path): path for path in (root, *(p.resolve() for p in args.others))}
    problems = check(root, others)
    for problem in problems:
        print(problem)
    print(
        f"{len(problems)} broken links, citations or install commands"
        if problems
        else "links, cited headings and install commands: ok"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
