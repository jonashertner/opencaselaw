"""Catalogue-only scholarship sources: served (Jonas, 2026-12-02), labelled as
catalogue records wherever they appear, and held back when the switch is off.
Offline; builds into tmp_path."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from search_stack import build_legal_scholarship as bls  # noqa: E402
from scrapers.scholarship.sources import catalogue_source_keys  # noqa: E402


def _shards(d: Path) -> None:
    d.mkdir()
    (d / "zora_law.jsonl").write_text(json.dumps({
        "source": "zora_law", "source_record_id": "oai:z:1",
        "title": "Ein Aufsatz zum Mietrecht", "year": 2020,
        "license": "info:eu-repo/semantics/openAccess"}) + "\n")
    (d / "helveticat_law.jsonl").write_text(json.dumps({
        "source": "helveticat_law", "source_record_id": "helveticat_law:991",
        "title": "Grundriss des Erbrechts", "year": 2001, "isbn": "9783727231247",
        "access": "catalogue_only", "license": "NB-open-data"}) + "\n")


def test_catalogue_sources_registered():
    assert catalogue_source_keys() == {"helveticat_law", "swisscovery_law"}


def _build(tmp_path, monkeypatch, serve: bool):
    monkeypatch.setattr(bls, "SERVE_CATALOGUE_SOURCES", serve)
    # the cache path is bound as a default argument: stub the step itself
    monkeypatch.setattr(bls, "backfill_fulltext_from_cache", lambda conn: 0)
    # no decisions.db / statutes.db under this root → citation step skipped
    monkeypatch.setattr(bls, "REPO_ROOT", tmp_path)
    jd = tmp_path / "shards"
    if not jd.exists():
        _shards(jd)
    db = tmp_path / f"ls_{serve}.db"
    summary = bls.build(db_path=db, jsonl_dir=jd, ok_db_path=tmp_path / "no_ok.db")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = conn.execute("SELECT source, isbn FROM publications ORDER BY source").fetchall()
    conn.close()
    return summary, rows


def test_catalogue_records_are_served_by_default():
    assert bls.SERVE_CATALOGUE_SOURCES is True


def test_builder_holds_catalogue_back_when_switched_off(tmp_path, monkeypatch):
    summary, rows = _build(tmp_path, monkeypatch, serve=False)
    assert [r[0] for r in rows] == ["zora_law"]
    assert summary["catalogue_held_back"] == ["helveticat_law"]


def test_builder_serves_catalogue_when_switched_on_and_keeps_isbn(tmp_path, monkeypatch):
    _, rows = _build(tmp_path, monkeypatch, serve=True)
    assert rows == [("helveticat_law", "9783727231247"), ("zora_law", None)]


def test_search_formatter_labels_catalogue_records():
    import mcp_server
    text = mcp_server._format_search_scholarship_response({
        "query": "Erbrecht", "count": 2, "results": [
            {"source": "helveticat_law", "year": 2001, "title": "Grundriss des Erbrechts",
             "pub_id": "helveticat_law:991", "url": "https://permalink.snl.ch/bib/sz991"},
            {"source": "zora_law", "year": 2020, "title": "Ein Aufsatz zum Erbrecht",
             "pub_id": "zora_law:1", "url": "https://zora"},
        ]})
    first, second = text.split("**2.**")
    assert "Catalogue record only" in first
    assert "Catalogue record only" not in second


def test_catalogue_records_rank_after_records_with_text(tmp_path, monkeypatch):
    """A short catalogue title beats an article on BM25; it must still come
    second (Jonas, 2026-12-02), in relevance order, year order and browse."""
    import mcp_server
    monkeypatch.setattr(bls, "SERVE_CATALOGUE_SOURCES", True)
    monkeypatch.setattr(bls, "backfill_fulltext_from_cache", lambda conn: 0)
    monkeypatch.setattr(bls, "REPO_ROOT", tmp_path)
    jd = tmp_path / "shards"
    jd.mkdir()
    (jd / "zora_law.jsonl").write_text(json.dumps({
        "source": "zora_law", "source_record_id": "oai:z:1", "year": 2015,
        "title": "Zur Frage der Kündigung bei Zahlungsverzug des Mieters im schweizerischen Mietrecht",
        "authors": ["Muster, Anna"], "license": "info:eu-repo/semantics/openAccess"}) + "\n")
    (jd / "swisscovery_law.jsonl").write_text(json.dumps({
        "source": "swisscovery_law", "source_record_id": "swisscovery_law:9", "year": 2020,
        "title": "Mietrecht Kündigung", "authors": ["Muster, Anna"],
        "access": "catalogue_only"}) + "\n")
    db = tmp_path / "ls.db"
    bls.build(db_path=db, jsonl_dir=jd, ok_db_path=tmp_path / "no_ok.db")
    monkeypatch.setattr(mcp_server, "LEGAL_SCHOLARSHIP_DB_PATH", db)

    def order(**kw):
        return [r["source"] for r in mcp_server.search_scholarship(**kw)["results"]]

    assert order(query="Mietrecht Kündigung") == ["zora_law", "swisscovery_law"]
    assert order(query="Mietrecht Kündigung", sort="year") == ["zora_law", "swisscovery_law"]
    assert order(author="Muster") == ["zora_law", "swisscovery_law"]
    assert order(query="Mietrecht", source="swisscovery_law") == ["swisscovery_law"]
