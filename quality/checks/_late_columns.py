"""One shared pass over the `decisions` columns stored after `full_text`.

`full_text` is ordinal 22 of 36 in the record, and almost every row's
payload spills into an overflow-page chain. SQLite stores a record's columns
in order, so reading any column after `full_text` — `source_url` (25),
`content_hash` (32) — means following that row's whole chain: on production a
full scan that touches one of them reads ~70 GB, against a few GB for a scan
of the early columns.

Three gate checks need such a column for every row, and each used to make its
own pass:

  urls.no_relative_source_urls    COUNT(*) WHERE source_url NOT LIKE 'http%',
                                  then the same scan again for a 5-row sample
  urls.http_when_https_available  GROUP BY scheme over source_url
  dates.decision_after_scrape     decision_date later than scraped_at
                                  (added 2026-11-25 to the shared pass)
  duplicates.court_docket_collisions
                                  GROUP BY court, docket_number, content_hash,
                                  then the same scan again, ORDER BY n DESC,
                                  for the sample

Without `sqlite_stat1` (the build never runs ANALYZE) the planner answers the
GROUP BY on (court, docket_number, content_hash) by walking
`idx_decisions_court`, which is not covering: it visits every row in court
order rather than rowid order and walks each row's overflow chain to reach
`content_hash` — and when any duplicate group exists it does all of that a
second time for the sample. Because the check is a passing WARNING the gate
report filters it out, so its cost never appeared next to the URL checks'. In
the production
gate reports from 2026-09 and 2026-10 the run either ends ~20 s after the two
URL checks (~1,600-2,100 s each) or runs on for another several hundred to
1,700 s with no visible check to account for it; this is the only other check
in the gate that reads a column past `full_text` for every row.

`census()` replaces all of that with one sequential scan (`NOT INDEXED`, so
the planner cannot pick the court index), grouped once by
(court, docket_number, content_hash), carrying the URL counters as aggregates.
Every number the three checks report comes from the same predicates they used
before, so the verdicts are unchanged. The result is memoised per database
path and shared under a lock, as in exports._draw_pool: the first check to
arrive pays for the pass, the others wait for it — even when quick_publish
swaps a new file in under that path mid-run (see `_cache_key`).
"""
from __future__ import annotations

import heapq
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field

SAMPLE_LIMIT = 5

_URL_PRESENT = "source_url IS NOT NULL AND source_url != ''"
_URL_RELATIVE = f"{_URL_PRESENT} AND source_url NOT LIKE 'http%'"
_URL_HTTP = f"{_URL_PRESENT} AND source_url LIKE 'http://%'"

# Hosts whose http:// links are correct because the site has no working
# https (checked 2026-11-25): relevancy.bger.ch answers https by redirecting
# back to http://, www.jurisprudence.vd.ch has no TLS listener. Rows on
# these hosts are counted apart, so urls.http_count measures only links
# that could be upgraded. Re-check a host before adding or removing it.
HTTP_ONLY_HOSTS = ("relevancy.bger.ch", "www.jurisprudence.vd.ch")
_URL_HTTP_ONLY_HOST = (
    f"{_URL_HTTP} AND ("
    + " OR ".join(f"source_url LIKE 'http://{h}/%'" for h in HTTP_ONLY_HOSTS)
    + ")"
)

# A decision cannot be dated after the day we scraped it: such a date is a
# typo in the source (fr_gerichte 605 2025 140, printed 2027-07-27, scraped
# 2026-09-15). The window check in dates.py lets typos up to a year ahead
# through; this one has no tolerance. Only ISO-shaped scraped_at values are
# compared, so another format can never pass for a later date.
_DATE_AFTER_SCRAPE = (
    "decision_date IS NOT NULL AND scraped_at GLOB "
    "'[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]*' "
    "AND decision_date > substr(scraped_at, 1, 10)"
)

PASS_SQL = f"""
    SELECT court, docket_number, content_hash,
           COUNT(*) AS n,
           SUM({_URL_PRESENT}) AS n_url,
           SUM({_URL_RELATIVE}) AS n_relative,
           SUM({_URL_HTTP}) AS n_http,
           SUM({_URL_HTTP_ONLY_HOST}) AS n_http_only_host,
           MIN(CASE WHEN {_URL_RELATIVE} THEN rowid END) AS relative_rowid,
           SUM({_DATE_AFTER_SCRAPE}) AS n_after_scrape,
           MIN(CASE WHEN {_DATE_AFTER_SCRAPE} THEN rowid END) AS after_rowid
    FROM decisions NOT INDEXED
    GROUP BY court, docket_number, content_hash
"""


@dataclass
class LateColumnCensus:
    """Everything the three checks need, from one pass."""
    n_url: int = 0                 # rows with a non-empty source_url
    n_relative: int = 0            # ... that do not start with http (any case)
    n_http: int = 0                # ... that start with http://
    n_http_only_host: int = 0      # ... of which on an HTTP_ONLY_HOSTS host
    relative_rowids: list[int] = field(default_factory=list)
    n_after_scrape: int = 0        # decision_date later than scraped_at's day
    after_scrape_rowids: list[int] = field(default_factory=list)
    dup_groups: int = 0            # (court, docket, content_hash) groups > 1 row
    dup_sample: list[dict] = field(default_factory=list)
    elapsed_s: float = 0.0


_lock = threading.Lock()
_cache: dict[str, LateColumnCensus] = {}


def _scan(conn: sqlite3.Connection) -> LateColumnCensus:
    started = time.monotonic()
    out = LateColumnCensus()
    relative: list[int] = []
    after: list[int] = []
    dups: list[tuple[int, int, tuple]] = []
    cur = conn.cursor()
    cur.row_factory = None          # plain tuples: ~1M groups on production
    for i, (court, docket, chash, n, n_url, n_rel, n_http, n_http_only,
            rel_rowid, n_after, after_rowid) in enumerate(cur.execute(PASS_SQL)):
        out.n_url += n_url
        out.n_relative += n_rel
        out.n_http += n_http
        out.n_http_only_host += n_http_only
        if rel_rowid is not None:
            relative.append(rel_rowid)
        out.n_after_scrape += n_after or 0
        if after_rowid is not None:
            after.append(after_rowid)
        if n > 1 and docket and chash:
            out.dup_groups += 1
            item = (n, -i, (court, docket, chash))
            if len(dups) < SAMPLE_LIMIT:
                heapq.heappush(dups, item)
            else:
                heapq.heappushpop(dups, item)
    out.relative_rowids = heapq.nsmallest(SAMPLE_LIMIT, relative)
    out.after_scrape_rowids = heapq.nsmallest(SAMPLE_LIMIT, after)
    out.dup_sample = [
        {"court": c, "docket_number": d, "content_hash": h, "n": n}
        for n, _, (c, d, h) in sorted(dups, reverse=True)
    ]
    out.elapsed_s = round(time.monotonic() - started, 3)
    return out


def _cache_key(db_path: str | None) -> str | None:
    """The database path alone: one gate run, one pass.

    The key used to carry the file's size and mtime as well. On 2026-12-07
    bger-poller's quick_publish swapped a new decisions.db in at 13:14:44,
    30 s into the gate (publish.py releases its lock at OCL_SWAP_DONE, so
    this is allowed for the rest of the build). The two checks that had
    started at 13:14 scanned the old file; the two URL checks, queued
    behind them for a worker slot, started at 13:17 and 13:20, saw a new
    size and mtime, waited for the first pass and then made a second one:
    3,512 s against the gate's 3,600 s limit, where the pass itself took
    ~1,800 s.

    Keying on the path is safe because the only caller is the gate, a fresh
    process per run (quality/cli.py), so the memo never outlives one run.
    quick_publish copies the database and appends to the copy, so the
    rowids a census hands to the sample queries still name the same rows
    in the swapped-in file. Rows the poller adds during the gate are not
    counted in these four checks; the next run counts them.
    """
    if not db_path:
        return None
    if not os.path.exists(db_path):
        return None
    return os.path.realpath(db_path)


def census(conn: sqlite3.Connection,
           db_path: str | None = None) -> LateColumnCensus:
    """The shared pass, computed once per database path per process.

    A file swapped in under the same path mid-run reuses the pass already
    made (see ``_cache_key``). Without a ``db_path`` (a direct call on a
    bare connection) nothing is cached and every call scans.
    """
    key = _cache_key(db_path)
    if key is None:
        return _scan(conn)
    with _lock:
        hit = _cache.get(key)
        if hit is None:
            hit = _scan(conn)
            _cache[key] = hit
    return hit


def _reset_cache() -> None:
    """Drop the memoised census. For tests — the gate is a fresh process."""
    with _lock:
        _cache.clear()
