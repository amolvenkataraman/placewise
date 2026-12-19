"""The scalar-or-array convention every toolkit function follows."""

import numpy as np


def as_floats(*values):
    """Each value as a float64 array (0-d for scalars), for broadcasting."""
    return tuple(np.asarray(v, dtype=np.float64) for v in values)


def out(value):
    """A plain Python value for a 0-d result, so scalar callers never see numpy types; arrays
    unchanged."""
    value = np.asarray(value)
    return value.item() if value.ndim == 0 else value


def wrap_lon(lon):
    """Longitude in [-180, 180)."""
    return (np.asarray(lon, dtype=np.float64) + 180.0) % 360.0 - 180.0


def elementwise(fn, columns, *scalars, typed=()):
    """fn(*typed, *columns, *scalars) of the compiled module over broadcast arrays, which it takes
    flat: `typed` as they are (zones, hemispheres), `columns` as float64. Its answer (an array, or a
    tuple of them) in their shape, plain values for scalars."""
    arrays = np.broadcast_arrays(*typed, *as_floats(*columns))
    shape = arrays[0].shape
    answer = fn(*(np.ascontiguousarray(a.ravel()) for a in arrays), *scalars)
    if isinstance(answer, tuple):
        return tuple(out(a.reshape(shape)) for a in answer)
    return out(answer.reshape(shape))
