"""A second run of stiftungsaufsicht / grundbuch_kantone adds nothing (2026-11-30).

Both scrapers re-appended every document each week (+389 / +177 "new",
0 skipped). Three faults, each hidden behind the one before it:

1. The revision key lived only in the stub, so the stored record read back
   as revision "" and every document looked re-issued (fixed in base.run).
2. grundbuch_kantone's ZH download pages read out["body_text"] for a date
   fallback; a known document comes back from with_body() without text,
   so the first run that recognised anything crashed with KeyError.
3. Four ESA FAQ questions are asked twice with different answers; keyed by
   the question alone, the pair shared one id and flipped every run.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scrapers.practice import grundbuch_kantone as gk  # noqa: E402
from scrapers.practice import stiftungsaufsicht as sa  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "practice"


class _Resp:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


def _lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


# ── grundbuch_kantone: ZH downloads ─────────────────────────────────────

class _ZhDownloads(gk.GrundbuchKantoneScraper):
    REQUEST_DELAY = 0

    def __init__(self, tmp):
        self.OUTPUT_DIR = Path(tmp)
        self.fetched: list[str] = []
        super().__init__()

    def get(self, url, **kw):
        if url.endswith("/de/downloads/grundbuch"):
            return _Resp((FIX / "grundbuch_zh_downloads_grundbuch.html").read_text(encoding="utf-8"))
        raise RuntimeError("offline")              # notariat page: logged, no rows

    def fetch_pdf_text(self, pdf_url):
        self.fetched.append(pdf_url)
        return f"Merkblatt vom 1. März 2024 zu {pdf_url}"

    def discover_documents(self):
        yield from self._discover_zh_downloads()


def test_grundbuch_second_run_skips_known_downloads(tmp_path):
    first = _ZhDownloads(tmp_path).run()
    assert first["new"] > 0 and first["failed"] == 0
    second_scraper = _ZhDownloads(tmp_path)
    second = second_scraper.run()                   # KeyError: 'body_text' before the fix
    assert second == {**second, "new": 0, "skipped": first["new"], "failed": 0}
    assert second_scraper.fetched == []
    rows = _lines(tmp_path / "grundbuch_kantone.jsonl")
    assert len(rows) == first["new"]
    assert all(r["revision"] == r["pdf_url"] for r in rows)


# ── stiftungsaufsicht: ESA FAQ ──────────────────────────────────────────

_FAQ_ROWS = [
    {"section": "EasyGov", "question": "Kann die Stiftung ohne Revisionsstelle wechseln?",
     "answer": "Ja, unter Bedingungen."},
    {"section": "Allgemein", "question": "Was ist eine Stiftung?", "answer": "Ein Vermögen."},
    {"section": "Revision", "question": "Kann die Stiftung ohne Revisionsstelle wechseln?",
     "answer": "Nein, nicht bei Pflicht zur Revision."},
]


class _Faq(sa.StiftungsaufsichtScraper):
    REQUEST_DELAY = 0

    def __init__(self, tmp):
        self.OUTPUT_DIR = Path(tmp)
        super().__init__()

    def discover_documents(self):
        yield from self._faq(sa.Page("ESA", f"{sa.ESA}/de/faq", "de", "faq"), "")


def test_repeated_faq_question_gets_its_own_id(tmp_path, monkeypatch):
    monkeypatch.setattr(sa, "parse_faq", lambda html: [dict(r) for r in _FAQ_ROWS])
    stubs = list(_Faq(tmp_path).discover_documents())
    ids = [s["sa_id"] for s in stubs]
    assert len(set(ids)) == 3
    assert ids[2] == ids[0] + "_2"                  # the first keeps the existing id
    assert stubs[2]["doc_number"] == stubs[0]["doc_number"] + "_2"


def test_faq_second_run_adds_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(sa, "parse_faq", lambda html: [dict(r) for r in _FAQ_ROWS])
    assert _Faq(tmp_path).run()["new"] == 3
    second = _Faq(tmp_path).run()
    assert second["new"] == 0 and second["skipped"] == 3
    assert len(_lines(tmp_path / "stiftungsaufsicht.jsonl")) == 3


def test_edited_faq_answer_is_picked_up(tmp_path, monkeypatch):
    monkeypatch.setattr(sa, "parse_faq", lambda html: [dict(r) for r in _FAQ_ROWS])
    _Faq(tmp_path).run()
    edited = [dict(r) for r in _FAQ_ROWS]
    edited[1]["answer"] = "Ein verselbständigtes Zweckvermögen."
    monkeypatch.setattr(sa, "parse_faq", lambda html: [dict(r) for r in edited])
    r = _Faq(tmp_path).run()
    assert r["new"] == 1 and r["skipped"] == 2
