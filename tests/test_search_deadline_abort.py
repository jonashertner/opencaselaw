"""Mid-query deadline abort via sqlite3 progress handler (integration evaluation 2026-07).

SEARCH_DEADLINE_MS was a cooperative soft deadline checked only BETWEEN
operations; a pathological in-flight FTS5 MATCH ran to the 120 s dispatch
timeout with nothing able to stop it. _deadline_abort installs a progress
handler for the duration of one statement and always clears it on exit.

Issue #176: the progress handler is opcode-based, so a MATCH that spends
its time reading decision texts from storage can miss the deadline
entirely. The same context manager now also interrupts the connection
when the wall-clock budget expires.
"""
from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import mcp_server as m  # noqa: E402

# A recursive CTE that takes long enough for the handler to fire.
SLOW_SQL = """
WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 3000000)
SELECT count(*) FROM c
"""

# Larger than any statement in these tests will execute, so the progress
# handler never runs and only the wall-clock interrupt can stop the query.
SILENT_HANDLER_OPCODES = 10**12

# Long enough that an unaborted run is clearly past a 0.25 s deadline.
LONG_SQL = """
WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 15000000)
SELECT count(*) FROM c
"""


def test_expired_deadline_aborts_in_flight_query():
    conn = sqlite3.connect(":memory:")
    deadline = time.monotonic() - 1  # already passed
    try:
        with m._deadline_abort(conn, deadline, n_opcodes=1000):
            try:
                conn.execute(SLOW_SQL).fetchall()
                raise AssertionError("query was not interrupted")
            except sqlite3.OperationalError as e:
                assert "interrupt" in str(e).lower()
    finally:
        conn.close()


def test_handler_cleared_after_exit():
    conn = sqlite3.connect(":memory:")
    deadline = time.monotonic() - 1
    try:
        with m._deadline_abort(conn, deadline, n_opcodes=1000):
            try:
                conn.execute(SLOW_SQL).fetchall()
            except sqlite3.OperationalError:
                pass
        # same connection, handler gone → the query completes
        (n,) = conn.execute(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 200000) "
            "SELECT count(*) FROM c").fetchone()
        assert n == 200000
    finally:
        conn.close()


def test_none_deadline_never_installs_handler():
    calls = []

    class Recorder:
        def set_progress_handler(self, *a):
            calls.append(a)

    with m._deadline_abort(Recorder(), None):
        pass
    assert calls == []


def test_future_deadline_lets_query_finish():
    conn = sqlite3.connect(":memory:")
    deadline = time.monotonic() + 30
    try:
        with m._deadline_abort(conn, deadline, n_opcodes=1000):
            (n,) = conn.execute(
                "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 100000) "
                "SELECT count(*) FROM c").fetchone()
        assert n == 100000
    finally:
        conn.close()


def test_deadline_aborts_even_when_progress_handler_cannot_fire():
    """Opcode callbacks are not a clock: a silent handler must not let the
    statement run past the wall-clock budget (issue #176)."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    deadline_s = 0.25
    t0 = time.monotonic()
    deadline = t0 + deadline_s
    interrupted = False
    try:
        with m._deadline_abort(conn, deadline, n_opcodes=SILENT_HANDLER_OPCODES):
            try:
                conn.execute(LONG_SQL).fetchall()
            except sqlite3.OperationalError as e:
                interrupted = "interrupt" in str(e).lower()
        elapsed = time.monotonic() - t0
        assert interrupted, "query ran to completion with a silent progress handler"
        assert elapsed < 1.0, f"deadline overrun: {elapsed:.3f}s for a {deadline_s:.2f}s budget"
        # The connection outlives the abort and must stay usable.
        (n,) = conn.execute("SELECT 1").fetchone()
        assert n == 1
    finally:
        conn.close()


def test_watchdog_does_not_interrupt_after_exit():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    deadline = time.monotonic() + 0.05
    try:
        with m._deadline_abort(conn, deadline, n_opcodes=SILENT_HANDLER_OPCODES):
            (n,) = conn.execute("SELECT 1").fetchone()
            assert n == 1
        # Deadline has now passed, but the guarded statement is over.
        time.sleep(0.08)
        (n,) = conn.execute(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 50000) "
            "SELECT count(*) FROM c").fetchone()
        assert n == 50000
    finally:
        conn.close()


def _file_backed_fts(tmp_path):
    db = tmp_path / "decisions.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE VIRTUAL TABLE decisions_fts USING fts5("
        "decision_id, court, canton, docket_number, language, title, regeste, full_text);"
        "CREATE TABLE decisions (decision_id TEXT, court TEXT, canton TEXT, chamber TEXT,"
        " docket_number TEXT, decision_date TEXT, language TEXT, title TEXT, regeste TEXT,"
        " full_text TEXT, source_url TEXT, pdf_url TEXT);"
    )
    pad = ("Haftung Geltendmachung lorem ipsum dolor sit amet " * 40)
    for i in range(1, 401):
        body = f"{pad} unique{i}"
        conn.execute(
            "INSERT INTO decisions_fts (rowid, decision_id, court, canton, docket_number,"
            " language, title, regeste, full_text)"
            " VALUES (?,?,'bger','CH',?,'de','Titel','Regeste Haftung',?)",
            (i, f"bger_{i}", f"1A_{i}/2020", body),
        )
        conn.execute(
            "INSERT INTO decisions (rowid, decision_id, court, canton, chamber, docket_number,"
            " decision_date, language, title, regeste, full_text, source_url, pdf_url)"
            " VALUES (?,?,'bger','CH','',?,'2020-01-01','de','Titel','Regeste Haftung',?,"
            "'http://x','http://x.pdf')",
            (i, f"bger_{i}", f"1A_{i}/2020", body),
        )
    conn.commit()
    conn.close()
    ro = sqlite3.connect(f"file:{db}?mode=ro", uri=True, check_same_thread=False)
    ro.row_factory = sqlite3.Row
    return ro


_RANK_SQL = """
SELECT d.decision_id, d.full_text AS full_text_raw,
       snippet(decisions_fts, 7, '<mark>', '</mark>', '...', 40) as snippet,
       bm25(decisions_fts) as bm25_score
FROM decisions_fts
JOIN decisions d ON d.rowid = decisions_fts.rowid
WHERE decisions_fts MATCH ?
ORDER BY bm25_score ASC
LIMIT ?
"""


def test_file_backed_or_match_does_not_outrun_deadline(tmp_path):
    """The ranking SELECT reads full texts; a short deadline must still bound it."""
    conn = _file_backed_fts(tmp_path)
    deadline_s = 0.05
    t0 = time.monotonic()
    interrupted = False
    rows = None
    try:
        with m._deadline_abort(conn, t0 + deadline_s, n_opcodes=SILENT_HANDLER_OPCODES):
            try:
                rows = conn.execute(
                    _RANK_SQL, ("Haftung OR Geltendmachung", 60)
                ).fetchall()
            except sqlite3.OperationalError as e:
                interrupted = "interrupt" in str(e).lower()
        elapsed = time.monotonic() - t0
        if interrupted:
            assert elapsed < 0.5, f"interrupted too late: {elapsed:.3f}s"
        else:
            assert rows is not None
            assert elapsed < 0.5, f"OR match overran a short deadline: {elapsed:.3f}s"
        (n,) = conn.execute("SELECT count(*) FROM decisions").fetchone()
        assert n == 400
    finally:
        conn.close()


def test_search_inner_marks_partial_when_match_is_aborted(monkeypatch):
    raw = sqlite3.connect(":memory:", check_same_thread=False)
    raw.row_factory = sqlite3.Row
    raw.executescript(
        "CREATE VIRTUAL TABLE decisions_fts USING fts5("
        "decision_id, court, canton, docket_number, language, title, regeste, full_text);"
        "CREATE TABLE decisions (decision_id TEXT, court TEXT, canton TEXT, chamber TEXT,"
        " docket_number TEXT, decision_date TEXT, language TEXT, title TEXT, regeste TEXT,"
        " full_text TEXT, source_url TEXT, pdf_url TEXT);"
    )
    raw.execute(
        "INSERT INTO decisions_fts (rowid, decision_id, court, canton, docket_number, language, title, regeste, full_text)"
        " VALUES (1,'bger_x','bger','CH','1A_1/2020','de','Notwehr','r','Notwehr Putativnotwehr text')"
    )
    raw.execute(
        "INSERT INTO decisions (rowid, decision_id, court, canton, chamber, docket_number, decision_date,"
        " language, title, regeste, full_text, source_url, pdf_url)"
        " VALUES (1,'bger_x','bger','CH','','1A_1/2020','2020-01-01','de','Notwehr','r','Notwehr Putativnotwehr text','http://x','http://x.pdf')"
    )
    raw.commit()

    class _SlowMatchConn:
        def __init__(self, conn):
            self._conn = conn

        def execute(self, sql, params=()):
            # The ranking MATCH is replaced with a long statement so the
            # deadline has to abort in-flight SQL rather than a Python sleep.
            if "ORDER BY bm25_score" in str(sql):
                return self._conn.execute(LONG_SQL)
            return self._conn.execute(sql, params)

        def __getattr__(self, name):
            return getattr(self._conn, name)

    conn = _SlowMatchConn(raw)

    monkeypatch.setattr(m, "SEARCH_DEADLINE_MS", 80)
    monkeypatch.setattr(
        m, "_analyze_query",
        lambda q, d, **kw: ([{"query": "Notwehr", "name": "nl_or", "weight": 1.0}], [], {}, "empty"),
    )
    monkeypatch.setattr(m, "_rerank_rows", lambda *a, **k: [])
    monkeypatch.setattr(m, "_load_graph_signal_map", lambda *a, **k: {})
    for nm in ("_search_vectors", "_search_vectors_chunks", "_search_sparse", "_search_statute_graph"):
        monkeypatch.setattr(m, nm, lambda *a, **k: {})

    meta: dict = {}
    t0 = time.monotonic()
    rows, _total = m._search_fts5_inner(
        conn, "Notwehr", None, None, None, None, None, None, None, None, 5, meta=meta)
    elapsed = time.monotonic() - t0
    raw.close()
    assert elapsed < 1.0, f"search hung past the deadline: {elapsed:.3f}s"
    assert meta.get("deadline_partial") is True
    assert rows == []


def test_strategy_loop_wires_the_abort():
    src = Path(REPO / "mcp_server.py").read_text(encoding="utf-8")
    assert "with _deadline_abort(conn, _deadline):" in src
    # partial-result disclosure, never an error
    assert '"deadline_partial"' in src or "deadline_partial" in src
    # wall-clock interrupt, not only the opcode progress handler
    assert "interrupt" in src
    assert "_sqlite_interrupt" in src
