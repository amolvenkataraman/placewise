"""placewise._core: the compiled module (crates/placewise-py)."""

import numpy as np
from numpy.typing import NDArray

__version__: str

def _sum_f64(values: NDArray[np.float64]) -> float: ...
