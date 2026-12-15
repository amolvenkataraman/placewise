"""placewise._core, the compiled module (crates/placewise-py): built, importable, versioned with the
package, and reading NumPy arrays in place."""

import re

import numpy as np
import pytest

import placewise
from placewise import _core


def _pep440(cargo_version):
    """Cargo's SemVer pre-release spelling as PEP 440: 0.1.0-alpha.2 -> 0.1.0a2."""
    return re.sub(
        r"-(alpha|beta|rc)\.(\d+)$",
        lambda m: {"alpha": "a", "beta": "b", "rc": "rc"}[m[1]] + m[2],
        cargo_version,
    )


def test_versioned_with_the_package():
    # Cargo.toml's workspace version and pyproject.toml's version move together
    assert _pep440(_core.__version__) == placewise.__version__


def test_numpy_arrays_cross_without_copying():
    values = np.arange(10, dtype=np.float64)
    assert _core._sum_f64(values) == 45.0
    assert _core._sum_f64(values[::2]) == 20.0  # strided view, read in place
    with pytest.raises(TypeError):
        _core._sum_f64(values.astype(np.float32))  # other dtypes are refused, not converted
