"""Same search arguments, same list (Mnemosyne 2026-12-02, "deine Suche würfelt").

The report: search_decisions("482 tiergerecht", 1995-1999, limit 100) returned
98, 100 and 94 rows seconds apart, 121 distinct decisions over three calls;
one call said has_more true and its offset-100 page was empty.

Cause: three Haiku answers shape the search (the structured parse adds
doctrine/synonym OR strategies and statute-graph refs, the expansion adds the
llm_expanded strategy and the vector query, the rerank moves the head). Haiku
5.5 rejects `temperature`, so each call answers differently, and each of the 8
workers cached its own answer. Separately, page 2 runs with a larger candidate
pool than page 1, so the head is re-ranked between pages.

Pinned here:
- SharedRamCache: first writer wins across instances (= workers), TTL from the
  first write, a broken path degrades instead of raising;
- the three LLM caches hand every worker the first answer written;
- a search repeated on a "different worker" (in-process caches cleared, a fake
  Haiku that answers differently every call) returns the identical list, and
  without the shared store the same set-up does not (the bug, reproduced);
- pages continue the served order: no repeats, no gaps, a repeat call repeats;
- pool_capped is set when a strategy fills its LIMIT, and not otherwise.

Offline: synthetic FTS5 corpus as in test_representation_search_collapse.py;
httpx.Client is replaced by a fake, no network.
"""
from __future__ import annotations

import itertools
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import mcp_server as m  # noqa: E402
import shared_ram_cache as src  # noqa: E402


# ── SharedRamCache ─────────────────────────────────────────────


def test_first_writer_wins_across_instances(tmp_path):
    path = str(tmp_path / "shm" / "c.db")
    worker_a = src.SharedRamCache(path, ttl_s=60)
    worker_b = src.SharedRamCache(path, ttl_s=60)
    assert worker_a.put("k", {"doctrine": "Tierschutz"}) == {"doctrine": "Tierschutz"}
    # B computed its own answer; it must adopt A's.
    assert worker_b.put("k", {"doctrine": "Tierwohl"}) == {"doctrine": "Tierschutz"}
    assert worker_b.get("k") == {"doctrine": "Tierschutz"}
    assert worker_a.get("missing") is None


def test_directory_is_private(tmp_path):
    path = tmp_path / "shm" / "c.db"
    src.SharedRamCache(str(path), ttl_s=60).put("k", 1)
    assert (path.parent.stat().st_mode & 0o777) == 0o700
    assert (path.stat().st_mode & 0o077) == 0


def test_expired_entry_is_replaced_and_ttl_counts_from_first_write(tmp_path, monkeypatch):
    path = str(tmp_path / "c.db")
    c = src.SharedRamCache(path, ttl_s=10)
    clock = [1000.0]
    monkeypatch.setattr(src.time, "time", lambda: clock[0])
    c.put("k", "old")
    clock[0] += 5
    c.replace("k", "grown")          # an extension keeps the first-write time
    clock[0] += 6                    # 11 s after the first write
    assert c.get("k") is None
    assert c.put("k", "new") == "new"


def test_unusable_path_degrades_to_caller_value(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    c = src.SharedRamCache(str(blocker / "sub" / "c.db"), ttl_s=60)  # parent is a file
    assert c.put("k", [1, 2]) == [1, 2]
    assert c.get("k") is None
    c.replace("k", [3])              # no raise
    assert c.enabled is False


def test_disabled_without_path():
    c = src.SharedRamCache(None, ttl_s=60)
    assert c.put("k", "v") == "v" and c.get("k") is None


# ── LLM caches across workers ──────────────────────────────────


@pytest.fixture
def shared_store(tmp_path, monkeypatch):
    store = src.SharedRamCache(str(tmp_path / "shm" / "llm.db"), ttl_s=3600)
    monkeypatch.setattr(m, "_SHARED_LLM_STORE", store)
    return store


def _worker_switch():
    """What a request landing on another worker sees: none of this worker's
    in-process answers."""
    for cache in (m._STRUCTURED_PARSE_CACHE, m._LLM_EXPANSION_CACHE,
                  m._LLM_RERANK_CACHE, m._SEARCH_RESULT_CACHE):
        cache.clear()


def test_shared_ttl_cache_returns_first_answer_to_every_worker(shared_store):
    _worker_switch()
    key = m._BoundedTTLCache.key_for("482 tiergerecht")
    assert m._STRUCTURED_PARSE_CACHE.set(key, {"doctrine": "A"}) == {"doctrine": "A"}
    _worker_switch()
    assert m._STRUCTURED_PARSE_CACHE.get(key) == {"doctrine": "A"}
    _worker_switch()
    assert m._STRUCTURED_PARSE_CACHE.set(key, {"doctrine": "B"}) == {"doctrine": "A"}


def test_shared_keys_carry_the_corpus_generation(shared_store, monkeypatch):
    _worker_switch()
    key = m._BoundedTTLCache.key_for("q")
    m._LLM_EXPANSION_CACHE.set(key, ["old corpus"])
    monkeypatch.setattr(m, "get_db_generation", lambda: 1_765_000_000)
    _worker_switch()
    assert m._LLM_EXPANSION_CACHE.get(key) is None


# ── Fake Haiku: a different answer on every call ───────────────

SYNONYMS = ["Tierschutz", "Tierwohl", "Stallhaltung"]


class _FakeResp:
    def __init__(self, text):
        self._json = {"content": [{"type": "text", "text": text}],
                      "usage": {"input_tokens": 1, "output_tokens": 1}}

    def raise_for_status(self):
        pass

    def json(self):
        return self._json


class _FakeHaiku:
    """Stands in for httpx.Client. Parse and expansion rotate through
    SYNONYMS; the rerank returns the shown ids in a rotated order."""

    def __init__(self):
        self.calls = itertools.count()
        self.n = 0

    def __call__(self, *a, **k):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, headers=None, json=None):
        self.n = next(self.calls)
        system = json["system"]
        user = json["messages"][0]["content"]
        word = SYNONYMS[self.n % len(SYNONYMS)]
        if system == m.STRUCTURED_PARSE_PROMPT:
            return _FakeResp(_json_dumps({"statutes": [], "doctrine": word,
                                          "synonyms": [word], "domain": "admin"}))
        if system == m.LLM_RERANK_PROMPT:
            ids = re.findall(r"^- (\S+) \(", user, flags=re.M)
            k = self.n % max(len(ids), 1)
            return _FakeResp(_json_dumps(ids[k:] + ids[:k]))
        return _FakeResp(word)  # expansion: one term per line


def _json_dumps(obj):
    return json.dumps(obj, ensure_ascii=False)


def _corpus_rows():
    rows = []
    n = 0

    def add(text, year):
        nonlocal n
        n += 1
        rows.append((f"zh_vg_{n:03d}", "zh_verwaltungsgericht", "ZH", f"VB.{year}.{n:05d}",
                     f"{year}-03-{(n % 27) + 1:02d}", None, text, f"https://zh/{n}"))

    for i in range(6):
        add(f"482 tiergerecht Haltung Entscheid {i}", 1995 + i % 5)
    for word in SYNONYMS:
        for i in range(8):
            add(f"{word} Rinder Verfügung Nummer {i}", 1995 + i % 5)
    return rows


def _build(path: Path, rows) -> str:
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE VIRTUAL TABLE decisions_fts USING fts5("
        "decision_id, court, canton, docket_number, language, title, regeste, full_text);"
        "CREATE TABLE decisions (decision_id TEXT PRIMARY KEY, court TEXT, canton TEXT,"
        " chamber TEXT, docket_number TEXT, decision_date TEXT, language TEXT, title TEXT,"
        " regeste TEXT, full_text TEXT, source_url TEXT, pdf_url TEXT);")
    for i, (did, court, canton, docket, date, regeste, text, url) in enumerate(rows, start=1):
        conn.execute(
            "INSERT INTO decisions_fts (rowid, decision_id, court, canton, docket_number,"
            " language, title, regeste, full_text) VALUES (?,?,?,?,?,'de','',?,?)",
            (i, did, court, canton, docket, regeste or "", text))
        conn.execute(
            "INSERT INTO decisions (rowid, decision_id, court, canton, chamber, docket_number,"
            " decision_date, language, title, regeste, full_text, source_url, pdf_url)"
            " VALUES (?,?,?,?,'',?,?,'de','',?,?,?,NULL)",
            (i, did, court, canton, docket, date, regeste, text, url))
    conn.commit()
    conn.close()
    return str(path)


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    dbp = _build(tmp_path / "d.db", _corpus_rows())

    def rconn():
        c = sqlite3.connect(dbp)
        c.row_factory = sqlite3.Row
        return c

    fake = _FakeHaiku()
    import httpx
    monkeypatch.setattr(httpx, "Client", fake)
    monkeypatch.setattr(m, "get_db", rconn)
    monkeypatch.setattr(m, "_get_graph_conn", lambda: None)
    monkeypatch.setattr(m, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(m, "LLM_EXPANSION_ENABLED", True)
    monkeypatch.setattr(m, "LLM_RERANK_ENABLED", True)
    monkeypatch.setattr(m, "LLM_RERANK_CONFIDENCE_GATE", 1e9)  # always rerank
    monkeypatch.setattr(m, "_llm_usage_log", lambda **k: None)
    monkeypatch.setattr(m, "_log_search_trace", lambda *a, **k: None)
    monkeypatch.setattr(m, "_search_vectors", lambda *a, **k: {})
    monkeypatch.setattr(m, "_search_vectors_chunks", lambda *a, **k: {})
    monkeypatch.setattr(m, "_search_sparse", lambda *a, **k: {})
    monkeypatch.setattr(m, "_search_statute_graph", lambda *a, **k: [])
    monkeypatch.setattr(m, "_past_deadline", lambda d: False)
    m._FTS_TOTAL_CACHE.clear()
    _worker_switch()
    yield fake
    m._FTS_TOTAL_CACHE.clear()
    _worker_switch()


def _search(**kw):
    args = dict(query="482 tiergerecht", date_from="1995-01-01", date_to="1999-12-31",
                limit=100)
    args.update(kw)
    meta: dict = {}
    rows, total = m.search_fts5(meta=meta, **args)
    return [r["decision_id"] for r in rows], total, meta


def test_bug_reproduced_without_the_shared_store(corpus):
    seen = set()
    for _ in range(3):
        _worker_switch()
        ids, _total, _meta = _search()
        seen.add(tuple(ids))
    assert len(seen) > 1, "fixture no longer reproduces the per-worker variance"


def test_same_arguments_same_list_on_every_worker(corpus, shared_store):
    lists = []
    for _ in range(4):
        _worker_switch()
        ids, total, _meta = _search()
        lists.append((tuple(ids), total))
    assert len(set(lists)) == 1
    assert len(lists[0][0]) > 6  # the expansion strategies did contribute


def test_year_slices_add_up_to_the_whole_range(corpus, shared_store):
    _worker_switch()
    whole, _t, _m = _search()
    years = []
    for y in range(1995, 2000):
        _worker_switch()
        ids, _t, _m = _search(date_from=f"{y}-01-01", date_to=f"{y}-12-31")
        years.extend(ids)
    assert len(years) == len(set(years))
    assert set(years) == set(whole)


def test_pages_continue_the_served_order(corpus, shared_store):
    _worker_switch()
    full, _t, _m = _search(limit=12)
    pages = []
    for off in (0, 4, 8):
        _worker_switch()
        ids, _t, _m = _search(limit=4, offset=off)
        pages.extend(ids)
    assert len(pages) == len(set(pages)), "a page repeated a hit"
    assert pages == full[:12]


def test_a_failed_llm_step_reads_but_never_writes_the_ledger(corpus, shared_store, monkeypatch):
    _worker_switch()
    good, _t, _m = _search(limit=5)
    # Next worker: the expansion call fails. It must serve the stored order,
    # and must not extend the ledger with its degraded plan.
    _worker_switch()
    m._STRUCTURED_PARSE_CACHE.clear()
    monkeypatch.setattr(m, "_expand_query_with_llm",
                        lambda q: (m._note_llm_degraded("expansion"), [])[1])
    degraded, _t, _m = _search(limit=10)
    assert degraded[:5] == good
    ledger_keys = [k for (k,) in sqlite3.connect(shared_store._path).execute(
        "SELECT k FROM kv WHERE k LIKE 'ledger:%'")]
    assert len(ledger_keys) == 1
    stored = shared_store.get(ledger_keys[0])
    assert stored == {"ids": good, "need": 5}


def test_stitch_keeps_prior_order_and_appends_new(shared_store):
    def entry(did, score):
        return (score, 0.0, 0, {"decision_id": did})

    ledger = {"key": "ledger:0:x"}
    shared_store.put("ledger:0:x", {"ids": ["b", "a"], "need": 2})
    out = m._stitch_page_ledger(
        ledger, [entry("a", 3), entry("c", 2), entry("b", 1), entry("d", 0)],
        need=4, persist=True)
    assert [e[3]["decision_id"] for e in out] == ["b", "a", "c", "d"]
    assert shared_store.get("ledger:0:x") == {"ids": ["b", "a", "c", "d"], "need": 4}
    # A shallower call never shrinks or rewrites the ledger.
    out = m._stitch_page_ledger(ledger, [entry("a", 1), entry("d", 0)], need=2, persist=True)
    assert [e[3]["decision_id"] for e in out] == ["a", "d"]
    assert shared_store.get("ledger:0:x") == {"ids": ["b", "a", "c", "d"], "need": 4}


def test_small_pages_after_a_big_page_follow_its_order(corpus, shared_store, monkeypatch):
    # VPS 2026-12-02: limit 100 wrote the ledger from a 400-row pool; limit-10
    # pages then planned a 60-row pool, missed ledger ids and shifted.
    monkeypatch.setattr(m, "MIN_CANDIDATE_POOL", 4)
    monkeypatch.setattr(m, "TARGET_POOL_MULTIPLIER", 1)
    _worker_switch()
    big, _t, _m = _search(query="Rinder", limit=24)
    pages = []
    for off in range(0, 24, 4):
        _worker_switch()
        ids, _t, _m = _search(query="Rinder", limit=4, offset=off)
        pages.extend(ids)
    assert pages == big


def test_date_sorted_search_keeps_date_order(corpus, shared_store):
    _worker_switch()
    ids, _t, _m = _search(sort="date_asc")
    rows = {r[0]: r[4] for r in _corpus_rows()}
    dates = [rows[i] for i in ids]
    assert dates == sorted(dates)


# ── pool_capped ────────────────────────────────────────────────


def test_pool_capped_when_a_strategy_fills_its_limit(corpus, shared_store, monkeypatch):
    monkeypatch.setattr(m, "MIN_CANDIDATE_POOL", 4)
    monkeypatch.setattr(m, "TARGET_POOL_MULTIPLIER", 1)
    _worker_switch()
    ids, _t, meta = _search(query="Rinder", limit=2)
    assert meta.get("pool_capped") is True


def test_pool_not_capped_when_every_match_fits(corpus, shared_store):
    _worker_switch()
    _ids, _t, meta = _search(query="tiergerecht Haltung", limit=100)
    assert not meta.get("pool_capped")


def test_contract_accepts_pool_capped():
    from research_contracts import SearchDecisionsResponse
    SearchDecisionsResponse.model_validate({
        "total": 3, "total_is_lower_bound": True, "results": [], "returned": 0,
        "limit": 10, "offset": 0, "has_more": False, "next_offset": None,
        "pool_capped": True})


def test_pool_capped_by_limit_alone(corpus, shared_store, monkeypatch):
    # One strategy, so the "strategies skipped" path cannot set the flag.
    monkeypatch.setattr(
        m, "_analyze_query",
        lambda q, d, **kw: ([{"query": q, "name": "nl_and", "weight": 1.0}], [], {}, "skipped"))
    monkeypatch.setattr(m, "MIN_CANDIDATE_POOL", 4)
    monkeypatch.setattr(m, "TARGET_POOL_MULTIPLIER", 1)
    _worker_switch()
    _ids, _t, meta = _search(query="Rinder", limit=2)
    assert meta.get("pool_capped") is True
    _worker_switch()
    _ids, _t, meta = _search(query="tiergerecht", limit=2, date_from="1995-01-01",
                             date_to="1995-12-31")
    assert not meta.get("pool_capped")


def test_rerank_order_is_reused_not_asked_again(corpus, shared_store, monkeypatch):
    calls = []
    orig_post = corpus.post

    def counting_post(url, headers=None, json=None):
        if json["system"] == m.LLM_RERANK_PROMPT:
            calls.append(1)
        return orig_post(url, headers=headers, json=json)

    monkeypatch.setattr(corpus, "post", counting_post)
    _worker_switch()
    first, _t, _m = _search()
    assert len(calls) == 1
    _worker_switch()
    again, _t, _m = _search()
    assert again == first
    assert len(calls) == 1, "the second worker asked Haiku again"


def test_stored_rerank_order_applies_past_the_deadline(shared_store, monkeypatch):
    monkeypatch.setattr(m, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(m, "LLM_RERANK_ENABLED", True)
    monkeypatch.setattr(m, "LLM_RERANK_CONFIDENCE_GATE", 1e9)
    rows = [(1.0 - i / 10, 0.0, i, {"decision_id": f"d{i}", "docket_number": f"D{i}",
                                     "regeste": ""}) for i in range(3)]
    user_msg = (f"Query: {m._llm_input_excerpt('q')}\n\nCandidates:\n"
                + "\n".join(f"- d{i} (D{i}): " for i in range(3)))
    import hashlib
    key = hashlib.sha256(user_msg.encode("utf-8", "replace")).hexdigest()
    _worker_switch()
    m._LLM_RERANK_CACHE.set(key, ["d2", "d1", "d0"])
    _worker_switch()
    monkeypatch.setattr(m, "_past_deadline", lambda d: True)
    out = m._apply_llm_rerank(rows, "q", deadline=0.0)
    top = sorted(out, key=lambda x: (-x[0], x[1], x[2]))[0][3]["decision_id"]
    assert top == "d2"


def test_later_calls_plan_their_pool_for_the_ledger_depth(corpus, shared_store, monkeypatch):
    planned = []
    orig = m._target_candidate_pool

    def spy(*, limit, offset=0, **kw):
        planned.append(limit + offset)
        return orig(limit=limit, offset=offset, **kw)

    monkeypatch.setattr(m, "_target_candidate_pool", spy)
    _worker_switch()
    _search(query="Rinder", limit=24)
    _worker_switch()
    _search(query="Rinder", limit=4, offset=8)
    assert planned == [24, 24]


def test_inherited_ledger_depth_is_capped(corpus, shared_store, monkeypatch):
    monkeypatch.setattr(m, "PAGE_LEDGER_INHERIT_MAX_NEED", 10)
    planned = []
    orig = m._target_candidate_pool

    def spy(*, limit, offset=0, **kw):
        planned.append(limit + offset)
        return orig(limit=limit, offset=offset, **kw)

    monkeypatch.setattr(m, "_target_candidate_pool", spy)
    _worker_switch()
    _search(query="Rinder", limit=24)
    _worker_switch()
    _search(query="Rinder", limit=4)
    assert planned == [24, 10]
