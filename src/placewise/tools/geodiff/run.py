"""Records every case's answer as a line of JSON: {"f", "args", "out"} or {"f", "args", "error",
"message"}. Where every argument is a number the same call is made once with arrays, so the
broadcasting path is recorded too ("f" ends in "[]")."""

import gzip
import json
import math
import warnings
from dataclasses import asdict, is_dataclass
from pathlib import Path

import numpy as np

from .cases import cases


def plain(value):
    """A JSON form that keeps every bit and the type: -0.0, NaN and infinities as strings."""
    if is_dataclass(value):
        return {k: plain(v) for k, v in asdict(value).items()}
    if isinstance(value, np.ndarray):
        return {"array": value.dtype.kind, "shape": list(value.shape), "values": plain(value.tolist())}
    if isinstance(value, tuple | list):
        return [plain(v) for v in value]
    if isinstance(value, float) and (
        not math.isfinite(value) or (value == 0 and math.copysign(1, value) < 0)
    ):
        return repr(value)
    return value


def answer(name, fn, args):
    record = {"f": name, "args": plain(args)}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            record["out"] = plain(fn(*args))
    except Exception as e:  # any exception is this input's answer
        record |= {"error": type(e).__name__, "message": str(e)}
    return record


def records():
    for name, fn, inputs in cases():
        answered = []
        for args in inputs:
            record = answer(name, fn, tuple(args))
            if "out" in record and all(isinstance(a, float) for a in args):
                answered.append(args)
            yield record
        widths = {len(a) for a in answered}
        if len(answered) > 1 and len(widths) == 1 and fn.__name__ not in ("validate", "format_dms"):
            record = answer(f"{name}[]", fn, tuple(np.array(c) for c in zip(*answered, strict=True)))
            if "out" in record:  # an array of radii is refused by NumPy, in each version's own words
                yield record


def restored(value):
    """The argument a recorded form (`plain`) stands for."""
    if isinstance(value, dict):
        return np.array([restored(v) for v in value["values"]], dtype=value["array"] + "8")
    if isinstance(value, list):
        return tuple(restored(v) for v in value)
    return float(value) if value in ("nan", "inf", "-inf", "-0.0") else value


def replayed(path):
    """Today's answers to the questions of the recording at `path`. Some inputs are themselves
    `geo`'s answers (a UTM position to read back), so a port would change questions made afresh."""
    functions = {name: fn for name, fn, _ in cases()}
    for record in read(path):
        yield answer(record["f"], functions[record["f"].removesuffix("[]")], restored(record["args"]))


def write(path, questions=None):
    n = 0
    # no name and no time in the header: the same answers are the same file
    with Path(path).open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as f:
        for record in records() if questions is None else replayed(questions):
            f.write((json.dumps(record, ensure_ascii=False) + "\n").encode())
            n += 1
    return n


def read(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]
