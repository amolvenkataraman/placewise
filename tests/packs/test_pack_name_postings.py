"""The trigram postings the writer stores for the fuzzy index (placewise.packs._names.postings);
the compiled search reads them (tests/packs/test_pack_names.py asks it)."""

import random

import numpy as np

from placewise.constants import names as nc
from placewise.packs._names.postings import Trigrams, _varint


def _unvarint(blob):
    """The values _varint encoded, decoded the plain way."""
    out, value, shift = [], 0, 0
    for byte in blob:
        value |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            out.append(value)
            value, shift = 0, 0
    return out


class _Table:
    def __init__(self, keys):
        self.keys = sorted(keys)

    def __len__(self):
        return len(self.keys)

    def decode_all(self):
        return "".join(self.keys), np.array([len(k) for k in self.keys], dtype=np.int64)


def _trigrams(key):
    padded = f" {key} "
    return {padded[i : i + 3] for i in range(len(key))}


def test_varint_round_trips_every_size():
    rng = np.random.default_rng(5)
    values = np.concatenate([[0, 1, 127, 128, 16383, 16384, 2**31 - 1, 2**40], rng.integers(0, 2**24, 500)])
    blob, ends = _varint(values)
    assert len(blob) == ends[-1] and ends[0] == 1 and ends[2] - ends[1] == 1 and ends[3] - ends[2] == 2
    assert _unvarint(blob) == values.tolist()


def test_packed_postings_list_each_trigrams_keys_ascending():
    rng = random.Random(11)
    words = ["toronto", "banana", "bananarama", "mississauga", "zürich", "東京", "a", "aaaa"]
    keys = set(words) | {
        "".join(rng.choice("abcdeé ") for _ in range(rng.randint(1, 12))) for _ in range(800)
    }
    table = _Table(keys)
    packed = Trigrams.build(table).packed()
    codes, start = packed[nc.TRIGRAM_CODES], packed[nc.TRIGRAM_START]
    counts, blob = packed[nc.TRIGRAM_COUNTS], packed[nc.TRIGRAM_POSTINGS]
    assert len(codes) == len(counts) == len(start) - 1 and np.all(np.diff(codes.astype(np.float64)) > 0)
    expected = {}
    for k, key in enumerate(table.keys):
        for t in _trigrams(key):
            code = (ord(t[0]) << 42) | (ord(t[1]) << 21) | ord(t[2])
            expected.setdefault(code, []).append(k)
    assert sorted(expected) == codes.tolist()
    for i, code in enumerate(codes.tolist()):
        deltas = _unvarint(blob[int(start[i]) : int(start[i + 1])])
        assert len(deltas) == counts[i]
        assert np.cumsum(deltas).tolist() == expected[code]
    # a key's distinct trigrams are its length, except where listed ("banana": "ana" twice)
    repeats = dict(packed[nc.TRIGRAM_REPEATS].tolist())
    for k, key in enumerate(table.keys):
        assert repeats.get(k, len(key)) == len(_trigrams(key)), key
    assert table.keys.index("banana") in repeats


def test_an_empty_trigram_index_packs():
    packed = Trigrams.build(_Table([])).packed()
    assert len(packed[nc.TRIGRAM_CODES]) == 0 and packed[nc.TRIGRAM_POSTINGS] == b""
