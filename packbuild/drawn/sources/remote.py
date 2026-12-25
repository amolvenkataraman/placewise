"""Some columns of some row groups of a remote parquet file, over HTTP ranges.

Overture's address and place files are 28 and 13 GB; a country's town and postcode texts are a few
MB of them. `Ranges` is the file object pyarrow reads from: the byte ranges of the columns wanted are
fetched ahead, neighbours in one request, and everything else on demand. One connection per object,
kept open, with retries: a dropped connection is normal over thousands of requests.
"""

import http.client
import io
import time
import urllib.parse
import urllib.request

RETRIES = 6
GAP = 64 << 10  # ranges closer than this are fetched together
FOOTER = 1 << 20


class Ranges(io.RawIOBase):
    """A seekable read-only file at `url`; `ahead(ranges)` fetches [(start, end)] into memory."""

    def __init__(self, url, size=None):
        self.url = url
        parts = urllib.parse.urlsplit(url)
        self.host, self.path = parts.netloc, parts.path
        self._http, self._at, self._kept = None, 0, []
        self.size = self._length() if size is None else size

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._at

    def seek(self, offset, whence=0):
        self._at = offset + (0, self._at, self.size)[whence]
        return self._at

    def read(self, size=-1):
        end = self.size if size is None or size < 0 else min(self._at + size, self.size)
        start, self._at = self._at, max(self._at, end)
        if end <= start:
            return b""
        for a, b, data in self._kept:
            if a <= start and end <= b:
                return data[start - a : end - a]
        return self._get(start, end)

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def ahead(self, ranges, gap=GAP):
        """Forget what was fetched ahead before, and fetch these."""
        self._kept = []
        for a, b in coalesce(ranges, gap):
            self._kept.append((a, b, self._get(a, b)))

    def _length(self):
        return int(self._ask("HEAD", {})[1]["Content-Length"])

    def _get(self, start, end):
        data, _ = self._ask("GET", {"Range": f"bytes={start}-{end - 1}"})
        if len(data) != end - start:
            raise OSError(f"{self.url}: asked for {end - start} bytes, got {len(data)}")
        return data

    def _ask(self, method, headers):
        for attempt in range(RETRIES):
            try:
                if self._http is None:
                    self._http = _connect(self.host)
                self._http.request(method, self.path, headers=headers)
                answer = self._http.getresponse()
                data = answer.read()
                if answer.status in (200, 206) and not (method == "GET" and answer.status == 200):
                    return data, answer.headers
                if answer.status not in (429, 500, 502, 503, 504):
                    raise ValueError(f"{self.url}: HTTP {answer.status}")
            except (OSError, http.client.HTTPException):
                if attempt == RETRIES - 1:
                    raise
            self._http = None
            time.sleep(0.5 * 2**attempt)
        raise OSError(f"{self.url}: no answer after {RETRIES} tries")


def coalesce(ranges, gap=GAP):
    """Sorted [(start, end)], with ranges closer than `gap` bytes joined."""
    out = []
    for a, b in sorted(ranges):
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def column_ranges(metadata, group, columns):
    """The byte ranges of `columns` (paths in the schema) in row group `group`."""
    row_group, out = metadata.row_group(group), []
    for i in range(row_group.num_columns):
        chunk = row_group.column(i)
        if chunk.path_in_schema in columns:
            start = chunk.data_page_offset
            if chunk.dictionary_page_offset is not None:
                start = min(start, chunk.dictionary_page_offset)
            out.append((start, start + chunk.total_compressed_size))
    return out


def _connect(host):
    proxy = urllib.request.getproxies().get("https")
    if not proxy or urllib.request.proxy_bypass(host):
        return http.client.HTTPSConnection(host, timeout=120)
    through = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
    connection = http.client.HTTPSConnection(through.hostname, through.port, timeout=120)
    connection.set_tunnel(host, 443)
    return connection
