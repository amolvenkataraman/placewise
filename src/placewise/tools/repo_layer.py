"""python -m placewise.tools.repo_layer [--check]: the shipped override rules the Rust core embeds.

The repo layer (src/placewise/overrides/repo/*, docs/overrides.md) is read by the Python package
from its files (placewise.overrides.load_overrides); the clients without a file system (the wasm
build and the npm package) read the same documents from the core, written here to one JSON file
the crate embeds: crates/placewise-engine/data/repo_overrides.json. Each document is
{"layer": "repo", "origin", "rules"}, cited as Python cites it ("repo:aliases.toml#1"), in the
order load_overrides reads them. `--check` exits 1 when the committed file differs from the
rule files (tests/tools/test_repo_layer.py runs the same comparison).
"""

import argparse
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "crates" / "placewise-engine" / "data" / "repo_overrides.json"


def documents():
    """The repo layer's documents as load_overrides reads them."""
    from placewise.config import _toml
    from placewise.overrides.loading import REPO_DIR, _repo_files

    return [
        {"layer": "repo", "origin": f"repo:{cited}", "rules": _toml.load(path)}
        for path, cited in _repo_files(REPO_DIR)
    ]


def render():
    return json.dumps(documents(), ensure_ascii=False, indent=1) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m placewise.tools.repo_layer", description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit 1 if the committed file is stale")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        if not args.out.is_file() or args.out.read_text(encoding="utf-8") != text:
            print(f"{args.out} is stale: run python -m placewise.tools.repo_layer", file=sys.stderr)
            return 1
        return 0
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out} ({len(text.encode()):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
