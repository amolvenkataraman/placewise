"""placewise._core, the compiled module (crates/placewise-py): built, importable, versioned with the
package, and reading NumPy arrays in place."""

import numpy as np
import pytest

import placewise
from placewise import _core
from placewise.tools.release import semver


def test_versioned_with_the_package():
    # Cargo.toml's workspace version and pyproject.toml's version move together
    assert _core.__version__ == semver(placewise.__version__)


def test_numpy_arrays_cross_without_copying():
    values = np.arange(10, dtype=np.float64)
    assert _core._sum_f64(values) == 45.0
    assert _core._sum_f64(values[::2]) == 20.0  # strided view, read in place
    with pytest.raises(TypeError):
        _core._sum_f64(values.astype(np.float32))  # other dtypes are refused, not converted
