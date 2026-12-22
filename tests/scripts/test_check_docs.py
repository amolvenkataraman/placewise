"""scripts/check_docs.py: broken links, anchors, cited headings and unpinned install commands are
found, sound ones are not."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/check_docs.py"
_spec = importlib.util.spec_from_file_location("check_docs", SCRIPT)
check_docs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_docs)

GUIDE = """# Guide

## Reading packs, in place

**Fuzzy matching.** Close spellings match when no name is the same.

## The `auto` mode
## Twice
## Twice

```
# not a heading
[not a link](nowhere.md)
```
"""


@pytest.fixture
def repository(tmp_path):
    """A function that writes files into a new repository and returns the problems found in it."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    def run(files, others=None):
        for name, text in {"docs/guide.md": GUIDE, **files}.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text, encoding="utf-8")
        return check_docs.check(tmp_path, {"placewise": tmp_path, **(others or {})})

    return run


@pytest.mark.parametrize(
    "link",
    [
        "docs/guide.md",
        "docs",
        "docs/guide.md#reading-packs-in-place",
        "docs/guide.md#the-auto-mode",
        "docs/guide.md#twice-1",
        "#readme",
        "https://example.org/nowhere.md#nothing",
        "https://github.com/amolvenkataraman/placewise/blob/master/docs/guide.md#twice",
        "https://github.com/amolvenkataraman/placewise/issues/17",
        "https://github.com/amolvenkataraman/placewise-data/blob/master/nowhere.md",
    ],
)
def test_sound_links(repository, link):
    assert repository({"README.md": f"# Readme\n\nSee [it]({link}).\n"}) == []


@pytest.mark.parametrize(
    ("link", "what"),
    [
        ("docs/nowhere.md", "no such file"),
        ("docs/guide.md#nothing", "no heading with that anchor"),
        ("docs/guide.md#not-a-heading", "no heading with that anchor"),
        ("#nothing", "no heading with that anchor"),
        ("../../outside.md", "outside the repository"),
        ("https://github.com/amolvenkataraman/placewise/blob/master/docs/nowhere.md", "no such file"),
    ],
)
def test_broken_links(repository, link, what):
    assert repository({"README.md": f"# Readme\n\nSee [it]({link}).\n"}) == [f"README.md:3: {link}: {what}"]


def test_llms_txt_is_checked_as_markdown(repository):
    link = "https://github.com/amolvenkataraman/placewise/blob/master/docs/nowhere.md"
    page = f"# placewise\n\n- [Guide](docs/guide.md#twice)\n- [Gone]({link}): notes\n"
    assert repository({"llms.txt": page, "other.txt": page}) == [f"llms.txt:4: {link}: no such file"]


def test_html_images_and_reference_links(repository):
    page = '<img src="missing.svg">\n\n[one][a]\n\n[a]: docs/missing.md\n'
    assert repository({"README.md": page}) == [
        "README.md:1: missing.svg: no such file",
        "README.md:5: docs/missing.md: no such file",
    ]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("a.py", '# read in place (docs/guide.md, "Reading packs, in place")\n'),
        ("a.py", '# a heading may wrap (docs/guide.md, "Reading\n# packs, in place") and go on\n'),
        ("a.py", 'x = [\n    "see docs/guide.md, \'no citation\'"]\nopen("docs/guide.md", "w")\n'),
        (
            "a.rs",
            '//! The start of one is enough (`docs/guide.md`, "Reading packs"), and\n//! a bold term.\n',
        ),
        ("a.rs", '/// docs/guide.md, "Twice" and "Fuzzy matching"\n'),
        ("a.toml", '# the rules of docs/guide.md ("The auto mode")\n'),
        ("a.json", '{"reason": "docs/guide.md, \\"Twice\\""}\n'),
        ("a.py", '# another repository\'s: research/census.md, "Terms"\n'),
    ],
)
def test_sound_citations(repository, name, text):
    assert repository({name: text}) == []


@pytest.mark.parametrize(
    ("name", "text", "what"),
    [
        ("a.py", '# one\n# two docs/guide.md, "Gone"\n', 'a.py:2: docs/guide.md, "gone": no such heading'),
        (
            "a.rs",
            '//! docs/guide.md,\n//! "Twice",\n//! "Gone"\n',
            'a.rs:1: docs/guide.md, "gone": no such heading',
        ),
        ("a.ts", "// docs/gone.md\n", "a.ts:1: docs/gone.md: no such document"),
        (
            "a.json",
            '{"r": "docs/guide.md, \\"Gone\\""}\n',
            'a.json:1: docs/guide.md, "gone": no such heading',
        ),
    ],
)
def test_broken_citations(repository, name, text, what):
    assert repository({name: text}) == [what]


def test_a_quoted_sentence_is_looked_up_in_the_text(repository):
    cite = '# docs/guide.md: "{}"\n'
    assert repository({"a.py": cite.format("Close spellings match when no name is the same")}) == []
    assert len(repository({"a.py": cite.format("one two three four five six seven eight")})) == 1


def test_another_repository_given_is_checked_too(repository, tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    (data / "research").mkdir()
    (data / "research/census.md").write_text("# Census\n", encoding="utf-8")
    cite = '# research/census.md, "Census" and research/gone.md\n'
    assert repository({"a.py": cite}, {"placewise-data": data}) == [
        "a.py:1: research/gone.md: no such document"
    ]


CARGO = '[workspace]\nmembers = ["crates/*"]\n\n[workspace.package]\nversion = "{}"\nedition = "2024"\n'
ASSETS = "https://github.com/amolvenkataraman/placewise/releases/expanded_assets"
PINNED = f"pip install --pre placewise --find-links {ASSETS}/v0.3.0-rc.4"


def test_the_pinned_command_comes_from_cargo_toml(tmp_path):
    assert check_docs.release(tmp_path) is None
    (tmp_path / "Cargo.toml").write_text(CARGO.format("0.3.0-rc.4"), encoding="utf-8")
    assert check_docs.install_command(check_docs.release(tmp_path)) == PINNED
    assert check_docs.install_command("0.3.0") == "pip install placewise"


@pytest.mark.parametrize(
    "page",
    [
        f"```\n{PINNED}\nplacewise data install usa\n```\n",
        f"1. Install it (`{PINNED}`), then\n",
        "Extras come from the index: `pip install 'placewise[provenance]'`, `pip install tomli`.\n",
        "```\npip install placewise[geodesic]\n```\n",
    ],
)
def test_sound_install_commands(repository, page):
    assert repository({"Cargo.toml": CARGO.format("0.3.0-rc.4"), "README.md": page}) == []


@pytest.mark.parametrize(
    ("name", "page", "line", "command"),
    [
        # master before #59: README.md's quick start and docs/use-cases.md's "On a device"
        (
            "README.md",
            "## Quick start\n\n```\npip install --pre placewise\n```\n",
            4,
            "pip install --pre placewise",
        ),
        (
            "docs/use-cases.md",
            "1. Install Python and `placewise` (`pip install --pre placewise`), and copy\n",
            1,
            "pip install --pre placewise",
        ),
        ("llms.txt", f"- `pip install placewise --find-links {ASSETS}/v0.3.0-rc.4`\n", 1, None),
        ("README.md", f"```\n{PINNED.replace('rc.4', 'rc.3')}  # the old one\n```\n", 2, None),
    ],
)
def test_unpinned_install_commands(repository, name, page, line, command):
    found = repository({"Cargo.toml": CARGO.format("0.3.0-rc.4"), name: page})
    assert [problem.split(": ", 1)[0] for problem in found] == [f"{name}:{line}"]
    assert found[0].endswith(f": install with `{PINNED}`")
    if command:
        assert f": `{command}`: " in found[0]


def test_a_template_names_the_release_tag(repository):
    page = (
        "<pre><code>pip install --pre placewise --find-links {`${repo}/releases/expanded_assets/v0.3.0-rc.3`}"
    )
    found = repository({"Cargo.toml": CARGO.format("0.3.0-rc.4"), "site/index.astro": page})
    assert found == ["site/index.astro:1: v0.3.0-rc.3: the release candidate is v0.3.0-rc.4"]
    assert repository({"site/index.astro": page.replace("rc.3", "rc.4")}) == []


def test_without_a_cargo_workspace_install_commands_are_not_checked(repository):
    assert repository({"README.md": "```\npip install --pre placewise\n```\n"}) == []
