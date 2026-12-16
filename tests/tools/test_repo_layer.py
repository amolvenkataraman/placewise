"""The repo layer the Rust core embeds (crates/placewise-engine/data/repo_overrides.json) stays
the Python package's shipped rule files, and the core cites its rules as Python does."""

from pathlib import Path

from placewise import _core
from placewise.overrides import load_overrides
from placewise.tools import repo_layer

# the checkout's copy: repo_layer.OUT is relative to the package, which the wheel tests import from
# site-packages (.github/workflows/wheels.yml)
OUT = Path(__file__).resolve().parents[2] / "crates" / "placewise-engine" / "data" / "repo_overrides.json"


def test_the_embedded_repo_layer_is_current():
    stale = "run: uv run python -m placewise.tools.repo_layer"
    assert repo_layer.main(["--check", "--out", str(OUT)]) == 0, stale


def test_the_core_reads_the_repo_layer_as_python():
    core = _core.Overrides.repo().explain()
    assert core == load_overrides(local_path=False).explain()
    assert core and all(r["origin"].startswith("repo:aliases.toml#") for r in core)
