"""Offline test: the daily BStGer run also walks recent PUBLICATIONS.

The court posts some judgments more than a year after the ruling (SK.2025.6: decided
2025-09-24, posted 2026-12-08). The 365-day decision-date window never sees them, so
discover_new adds a pass over rulings published in the last PUBLISHED_LOOKBACK_DAYS.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers import bstger as b  # noqa: E402

LATE = {
    "leid": "ff258525-b32d-342d-98a0-e21cb5acfe9e",
    "content": "Mehrfaches Ausnützen von Insiderinformationen",
    "metadataKeywordTextMap": {"title": ["SK.2025.6"], "fileName": ["20250924_SK_2025_6.pdf"]},
    "metadataDateMap": {"rulingDate": "2025-09-24T10:00:00.000Z",
                        "publicationDate": "2026-12-08T11:00:00.000Z"},
}


def test_daily_run_takes_late_publications(tmp_path, monkeypatch):
    s = b.BStGerScraper(state_dir=tmp_path)
    monkeypatch.setattr(s, "_discover_tpf", lambda first, last: iter(()))
    windows = []

    def fetch(ab_date, window_days, from_offset=0, date_field="rulingDate"):
        windows.append((date_field, ab_date))
        first = date_field == "publicationDate" and len(
            [w for w in windows if w[0] == "publicationDate"]) == 1
        docs = [LATE] if first else []
        return docs, len(docs), False, ab_date + timedelta(days=window_days)

    monkeypatch.setattr(s, "_fetch_window", fetch)
    stubs = list(s.discover_new())

    assert [st["docket_number"] for st in stubs] == ["SK.2025.6"]
    ruling_starts = [d for f, d in windows if f == "rulingDate"]
    pub_starts = [d for f, d in windows if f == "publicationDate"]
    assert ruling_starts[0] == date.today() - timedelta(days=s.DAILY_LOOKBACK_DAYS)
    assert pub_starts[0] == date.today() - timedelta(days=s.PUBLISHED_LOOKBACK_DAYS)


def test_since_runs_keep_the_decision_date_walk_only(tmp_path, monkeypatch):
    s = b.BStGerScraper(state_dir=tmp_path)
    monkeypatch.setattr(s, "_discover_tpf", lambda first, last: iter(()))
    fields = set()

    def fetch(ab_date, window_days, from_offset=0, date_field="rulingDate"):
        fields.add(date_field)
        return [], 0, False, ab_date + timedelta(days=window_days)

    monkeypatch.setattr(s, "_fetch_window", fetch)
    list(s.discover_new(since_date=(date.today() - timedelta(days=30)).isoformat()))
    assert fields == {"rulingDate"}
