"""The fuzzy index's trigram postings as the writer stores them in names/ (docs/pack-format-schema2.md,
"Name index"): each padded character trigram's ascending key numbers, delta- and varint-encoded.
The compiled reader (placewise-search, trigram.rs) reads them."""

import numpy as np

from placewise.constants import names as nc


def decode_keys(blob, offsets):
    """(every key as one str, each key's length in characters) of a key blob and its offsets."""
    return blob.decode("utf-8"), _char_lengths(blob, offsets)


def _char_lengths(blob, offsets):
    """Each key's bytes less its UTF-8 continuation bytes (found once: they are rare)."""
    offsets = np.asarray(offsets, dtype=np.int64)
    more = np.flatnonzero((np.frombuffer(blob, dtype=np.uint8) & 0xC0) == 0x80)
    owner = np.searchsorted(offsets, more, side="right") - 1
    return np.diff(offsets) - np.bincount(owner, minlength=len(offsets) - 1)


class Trigrams:
    """Postings from each padded character trigram (" to", "tor", ... "to ") to the keys holding
    it (ascending key numbers), built from the index's sorted name keys: a few hundred ms for a
    couple of hundred thousand keys."""

    def __init__(self, codes, start, postings, sizes, lengths):
        self.codes, self.start, self.postings = codes, start, postings
        self.sizes, self.lengths = sizes, lengths  # distinct trigrams and characters per key
        self.counts = np.diff(start)  # postings per trigram

    @classmethod
    def build(cls, table):
        if not len(table):
            empty = np.zeros(0, dtype=np.int64)
            return cls(empty.astype(np.uint64), np.zeros(1, np.int64), empty, empty, empty)
        text, lengths = table.decode_all()
        chars = np.frombuffer(text.encode("utf-32-le"), dtype=np.uint32).astype(np.uint64)
        owner = np.repeat(np.arange(len(lengths)), lengths)
        padded = np.full(len(chars) + 2 * len(lengths), ord(" "), dtype=np.uint64)
        padded[np.arange(len(chars)) + 2 * owner + 1] = chars
        at = np.arange(len(chars)) + 2 * owner  # key i's j-th trigram starts at its j-th character
        codes = _trigram_codes(padded, at)
        order = np.argsort(codes, kind="stable")  # stable: keys stay ascending within a trigram
        codes, owner = codes[order], owner[order]
        keep = np.r_[True, (codes[1:] != codes[:-1]) | (owner[1:] != owner[:-1])]
        codes, owner = codes[keep], owner[keep].astype(np.int32)
        distinct, first = np.unique(codes, return_index=True)
        start = np.append(first, len(codes)).astype(np.int64)
        sizes = np.bincount(owner, minlength=len(lengths))
        return cls(distinct, start, owner, sizes, lengths)

    def packed(self):
        """{file: contents} of the postings as names/ stores them (docs/pack-format.md)."""
        delta = self.postings.astype(np.int64)
        delta[1:] -= delta[:-1].copy()
        firsts = self.start[:-1][self.counts > 0]
        delta[firsts] = self.postings[firsts]  # each posting starts from its first key itself
        blob, ends = _varint(delta)
        byte_start = np.concatenate([[0], ends])[self.start]
        repeats = np.flatnonzero(self.sizes != self.lengths)
        return {
            nc.TRIGRAM_CODES: self.codes.astype(np.uint64),
            nc.TRIGRAM_START: byte_start.astype(np.uint32 if byte_start[-1] < 2**32 else np.int64),
            nc.TRIGRAM_COUNTS: self.counts.astype(np.int32),
            nc.TRIGRAM_REPEATS: np.stack([repeats, self.sizes[repeats]], axis=1).astype(np.int32),
            nc.TRIGRAM_POSTINGS: blob,
        }


def _varint(values):
    """(bytes, end of each value): non-negative ints, 7 bits per byte, low bits first, the high
    bit set on every byte but a value's last."""
    values = np.asarray(values, dtype=np.int64)
    size = np.ones(len(values), dtype=np.int64)
    for k in range(1, 9):
        size += values >= 1 << (7 * k)
    ends = np.cumsum(size)
    out = np.empty(int(ends[-1]) if len(ends) else 0, dtype=np.uint8)
    first = ends - size
    for k in range(int(size.max()) if len(size) else 0):
        has = np.flatnonzero(size > k)
        more = (size[has] > k + 1).astype(np.int64) << 7
        out[first[has] + k] = ((values[has] >> (7 * k)) & 0x7F) | more
    return out.tobytes(), ends


def _trigram_codes(padded, at):
    """21 bits per code point, three code points per trigram."""
    return (padded[at] << np.uint64(42)) | (padded[at + 1] << np.uint64(21)) | padded[at + 2]
