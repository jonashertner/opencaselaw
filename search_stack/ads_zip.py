"""Read members of the Bundesarchiv's open-data ZIP without downloading it.

The Federal Archives publish the whole Digitale Amtsdruckschriften portal
as open data (opendata.swiss dataset ``ads``, organisation
schweizerisches-bundesarchiv-bar, licence ``terms_open``): one ZIP of
97.3 GB at ``https://sfa-laboratory.ch/data/ads/ADS.zip`` (issued
2025-02-25, Last-Modified 2025-03-05), holding per publication a ZIP with
the PDF, a CSV of metadata and the OCR text, plus ``metadata_ads.csv`` and
a list of missing files. The server answers HTTP range requests, so
``zipfile`` can read the central directory at the end of the file and
extract single members with a few ranged GETs each — the Amtliches
Bulletin is fetched without the other ~90 % of the archive.

``RangeFile`` is a read-only, seekable file object over HTTP ranges with a
small block cache; ``open_remote_zip`` wraps it in ``zipfile.ZipFile``.
Requests are serial; ``min_interval`` spaces them.
"""
from __future__ import annotations

import io
import logging
import time
import zipfile
from typing import Callable

log = logging.getLogger("ads_zip")

ADS_URL = "https://sfa-laboratory.ch/data/ads/ADS.zip"
ADS_DATASET = "https://opendata.swiss/de/dataset/ads"
ADS_TERMS = "https://opendata.swiss/terms-of-use#terms_open"
USER_AGENT = "OpenCaseLaw/1.0 (non-profit legal corpus; +https://opencaselaw.ch)"

# get(url, headers, timeout) -> (status, headers, body)
RangeGet = Callable[[str, dict, float], tuple[int, dict, bytes]]


def _requests_get(session=None) -> RangeGet:
    import requests
    s = session or requests.Session()

    def _get(url, headers, timeout):
        r = s.get(url, headers=headers, timeout=timeout)
        return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content
    return _get


class RangeFile(io.RawIOBase):
    """Seekable read-only view of a remote file through Range requests."""

    def __init__(self, url: str, size: int | None = None, *, get: RangeGet | None = None,
                 block: int = 1 << 20, min_interval: float = 0.2, timeout: float = 120.0,
                 user_agent: str = USER_AGENT, max_cached_blocks: int = 64,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.url = url
        self._get = get or _requests_get()
        self.block = block
        self.min_interval = min_interval
        self.timeout = timeout
        self.headers = {"User-Agent": user_agent}
        self._sleep = sleep
        self._last = 0.0
        self._cache: dict[int, bytes] = {}
        self._order: list[int] = []
        self.max_cached_blocks = max_cached_blocks
        self.requests = 0
        self.bytes = 0
        self.pos = 0
        self.size = size if size is not None else self._probe_size()

    def _request(self, start: int, end: int) -> bytes:
        wait = self._last + self.min_interval - time.monotonic()
        if wait > 0:
            self._sleep(wait)
        status, headers, body = self._get(
            self.url, {**self.headers, "Range": f"bytes={start}-{end}"}, self.timeout)
        self._last = time.monotonic()
        self.requests += 1
        if status != 206:
            raise OSError(f"range {start}-{end}: HTTP {status} (server must answer 206)")
        self.bytes += len(body)
        return body

    def _probe_size(self) -> int:
        status, headers, body = self._get(self.url, {**self.headers, "Range": "bytes=0-0"}, self.timeout)
        self.requests += 1
        cr = headers.get("content-range", "")
        if status != 206 or "/" not in cr:
            raise OSError(f"no range support at {self.url} (HTTP {status}, {cr!r})")
        return int(cr.rsplit("/", 1)[1])

    # io.RawIOBase
    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self.pos = offset
        elif whence == io.SEEK_CUR:
            self.pos += offset
        elif whence == io.SEEK_END:
            self.pos = self.size + offset
        self.pos = max(0, self.pos)
        return self.pos

    def _block(self, i: int) -> bytes:
        b = self._cache.get(i)
        if b is None:
            start = i * self.block
            end = min(self.size, start + self.block) - 1
            b = self._request(start, end)
            self._cache[i] = b
            self._order.append(i)
            if len(self._order) > self.max_cached_blocks:
                self._cache.pop(self._order.pop(0), None)
        return b

    def read(self, n: int = -1) -> bytes:
        if self.pos >= self.size:
            return b""
        if n is None or n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        # Large reads (a whole member) go out as one ranged request.
        if n > 4 * self.block:
            data = self._request(self.pos, self.pos + n - 1)
            self.pos += len(data)
            return data
        out = bytearray()
        while n > 0:
            i, off = divmod(self.pos, self.block)
            chunk = self._block(i)[off:off + n]
            if not chunk:
                break
            out += chunk
            self.pos += len(chunk)
            n -= len(chunk)
        return bytes(out)

    def readinto(self, b) -> int:
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def open_remote_zip(url: str = ADS_URL, **kw) -> tuple[zipfile.ZipFile, RangeFile]:
    rf = RangeFile(url, **kw)
    return zipfile.ZipFile(io.BufferedReader(rf, buffer_size=1 << 16)), rf
