"""Offline tests for the Glarus listing walk (scrapers/cantonal/gl_gerichte.py).

Since ~2026-11-12 findinfo.gl.ch answers a listing page in about a minute and some
pages time out. The walk used to stop at the first failed page and report the run as
"OK, Errors: 0" (17 nights between 2026-11-18 and 2026-12-20). It now retries a page,
keeps walking past one that still fails, and raises once the walk is over, so the run
exits non-zero and scraper_health.json marks it FAILED.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import requests

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers.cantonal import gl_gerichte as g  # noqa: E402


def _page(n_first: int, count: int, total: int) -> str:
    rows = "".join(
        f'<tr><td><a href="x?nF30_KEY={n}&W10_KEY=77">OG {2026} {n}</a></td>'
        f"<td>01.12.2026</td></tr>"
        for n in range(n_first, n_first + count)
    )
    return f"<html><body>1 bis {count} von {total} gefundenen Entscheiden W10_KEY=77<table>{rows}</table></body></html>"


@pytest.fixture
def scraper(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "RESULTS_PER_PAGE", 2)
    monkeypatch.setattr(g, "PAGE_RETRY_PAUSE", 0)
    return g.GLGerichteScraper(state_dir=tmp_path)


class _Resp:
    def __init__(self, text):
        self.text = text


def test_walk_continues_past_a_failed_page_then_fails_the_run(scraper, monkeypatch):
    calls = []
    monkeypatch.setattr(scraper, "post", lambda url, **k: _Resp(_page(1, 2, 6)))

    def get(url, params=None, **k):
        page = int(params["nSeite"])
        calls.append(page)
        if page == 2:
            raise requests.ConnectionError("Read timed out")
        return _Resp(_page(2 * page - 1, 2, 6))

    monkeypatch.setattr(scraper, "get", get)
    seen = []
    with pytest.raises(RuntimeError, match=r"\[2\] of 3"):
        for stub in scraper.discover_new():
            seen.append(stub["docket_number"])
    # page 2 tried PAGE_ATTEMPTS times, page 3 still walked and yielded
    assert calls == [2] * g.PAGE_ATTEMPTS + [3]
    assert seen == ["OG 2026 1", "OG 2026 2", "OG 2026 5", "OG 2026 6"]


def test_a_page_that_recovers_on_retry_is_a_clean_run(scraper, monkeypatch):
    monkeypatch.setattr(scraper, "post", lambda url, **k: _Resp(_page(1, 2, 4)))
    attempts = {"n": 0}

    def get(url, params=None, **k):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise requests.ReadTimeout("slow")
        return _Resp(_page(3, 2, 4))

    monkeypatch.setattr(scraper, "get", get)
    assert [s["docket_number"] for s in scraper.discover_new()] == [
        "OG 2026 1", "OG 2026 2", "OG 2026 3", "OG 2026 4"]


def test_failed_initial_search_fails_the_run(scraper, monkeypatch):
    def post(url, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(scraper, "post", post)
    with pytest.raises(RuntimeError, match="initial search failed"):
        list(scraper.discover_new())
