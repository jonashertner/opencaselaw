"""Cross-worker key/value store in RAM (tmpfs), first writer wins.

Why it exists (Mnemosyne 2026-12-02, "deine Suche würfelt"): the same
search_decisions call returned 98, 100 and 94 rows within seconds. The
search plan depends on three Haiku outputs (structured parse, query
expansion, rerank order). Haiku 5.5 has no temperature setting, so each
call answers differently, and each of the 8 workers kept its own
in-process cache: a request got whichever answer its worker had seen
first. This store gives all workers ONE answer per input.

Contract:
  * `put(key, value)` stores `value` only if no live entry exists, and
    returns the stored entry. Two workers racing on the same key both end
    up using the first value written, never their own.
  * Entries live `ttl_s` seconds from the first write (not from last use),
    so retention is bounded whatever the traffic.
  * RAM only: the default directory is under /dev/shm (tmpfs), created
    0700, so nothing reaches disk and a reboot wipes it, as the
    in-process caches it replaces. Keys are digests computed by the
    caller; no query text is stored as a key.
  * Never raises. Any SQLite or filesystem error disables the store for
    the call (get -> None, put -> the caller's own value), so serving
    degrades to the old per-worker behaviour instead of failing.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time

logger = logging.getLogger(__name__)

DEFAULT_DIR = "/dev/shm/opencaselaw"


class SharedRamCache:
    """One SQLite file shared by every worker; one table, namespaced keys."""

    _PRUNE_EVERY = 256

    def __init__(self, path: str | None, *, ttl_s: float, max_rows: int = 50_000):
        self._path = path
        self._ttl = float(ttl_s)
        self._max_rows = int(max_rows)
        self._local = threading.local()
        self._puts = 0
        self._puts_lock = threading.Lock()
        self._disabled = not path
        self._init_lock = threading.Lock()
        self._initialised = False

    @property
    def enabled(self) -> bool:
        return not self._disabled

    # -- connection -------------------------------------------------
    def _conn(self) -> sqlite3.Connection | None:
        if self._disabled:
            return None
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        try:
            self._ensure_file()
        except OSError as exc:
            # The directory or file cannot exist here (read-only fs, a file
            # in the way): permanent, stop trying.
            logger.warning("shared RAM cache disabled (%s): %s", self._path, exc)
            self._disabled = True
            return None
        except sqlite3.Error as exc:
            # Another process or thread holds the lock while setting up the
            # file: transient, this call goes without, the next one retries.
            logger.debug("shared RAM cache setup deferred: %s", exc)
            return None
        try:
            conn = sqlite3.connect(self._path, timeout=0.5, isolation_level=None,
                                   check_same_thread=False)
            conn.execute("PRAGMA synchronous=OFF")
        except sqlite3.Error as exc:
            logger.debug("shared RAM cache connect failed: %s", exc)
            return None
        self._local.conn = conn
        return conn

    def _ensure_file(self) -> None:
        """Create the 0700 directory, the 0600 file and the schema, once per
        process. WAL lets the 8 workers read while one writes."""
        if self._initialised:
            return
        with self._init_lock:
            if self._initialised:
                return
            directory = os.path.dirname(self._path)
            # 0700: other local accounts cannot list or read the store, its
            # WAL or its shm file, whatever the process umask.
            os.makedirs(directory, mode=0o700, exist_ok=True)
            fd = os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(fd)
            conn = sqlite3.connect(self._path, timeout=2.0, isolation_level=None)
            try:
                if conn.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                    conn.execute("PRAGMA journal_mode=WAL")
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS kv ("
                    " k TEXT PRIMARY KEY, v TEXT NOT NULL, ts REAL NOT NULL"
                    ") WITHOUT ROWID")
                conn.execute("CREATE INDEX IF NOT EXISTS kv_ts ON kv(ts)")
            finally:
                conn.close()
            self._initialised = True

    # -- API ----------------------------------------------------------
    def get(self, key: str):
        conn = self._conn()
        if conn is None:
            return None
        try:
            row = conn.execute(
                "SELECT v FROM kv WHERE k = ? AND ts >= ?",
                (key, time.time() - self._ttl)).fetchone()
            return json.loads(row[0]) if row else None
        except Exception as exc:
            logger.debug("shared RAM cache get failed: %s", exc)
            return None

    def put(self, key: str, value):
        """Store `value` unless a live entry exists; return the live entry."""
        conn = self._conn()
        if conn is None:
            return value
        now = time.time()
        try:
            payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            # An expired row is replaced; a live one is kept (first writer wins).
            conn.execute(
                "INSERT INTO kv(k, v, ts) VALUES(?, ?, ?) "
                "ON CONFLICT(k) DO UPDATE SET v = excluded.v, ts = excluded.ts "
                "WHERE kv.ts < ?",
                (key, payload, now, now - self._ttl))
            row = conn.execute("SELECT v FROM kv WHERE k = ?", (key,)).fetchone()
            stored = json.loads(row[0]) if row else value
        except Exception as exc:
            logger.debug("shared RAM cache put failed: %s", exc)
            return value
        self._maybe_prune(conn, now)
        return stored

    def replace(self, key: str, value) -> None:
        """Overwrite unconditionally (for values that only ever grow, e.g. a
        page ledger extended by a later page). Keeps the first-write timestamp
        so the entry still expires `ttl_s` after it was created."""
        conn = self._conn()
        if conn is None:
            return
        now = time.time()
        try:
            payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            conn.execute(
                "INSERT INTO kv(k, v, ts) VALUES(?, ?, ?) "
                "ON CONFLICT(k) DO UPDATE SET v = excluded.v, "
                "ts = CASE WHEN kv.ts < ? THEN excluded.ts ELSE kv.ts END",
                (key, payload, now, now - self._ttl))
        except Exception as exc:
            logger.debug("shared RAM cache replace failed: %s", exc)
            return
        self._maybe_prune(conn, now)

    def _maybe_prune(self, conn: sqlite3.Connection, now: float) -> None:
        with self._puts_lock:
            self._puts += 1
            due = self._puts % self._PRUNE_EVERY == 0
        if not due:
            return
        try:
            conn.execute("DELETE FROM kv WHERE ts < ?", (now - self._ttl,))
            n = conn.execute("SELECT count(*) FROM kv").fetchone()[0]
            if n > self._max_rows:
                conn.execute(
                    "DELETE FROM kv WHERE k IN (SELECT k FROM kv ORDER BY ts LIMIT ?)",
                    (n - self._max_rows,))
        except Exception as exc:
            logger.debug("shared RAM cache prune failed: %s", exc)
