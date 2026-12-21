"""The new decision search of the Zurich courts (www.gerichte-zh.ch/entscheidsuche).

The courts relaunched publication in late 2026. The old livesearch still answers;
the scraper reads it first, then the new site's server-rendered lists (Neuheiten,
Zürcher Mietrechtspraxis). ZMP 2026 Nr. 19 (MJ250047-L, 30.11.2026) is on the new
site only. Fixtures are verbatim excerpts of the two lists (2026-12-20).
"""
from __future__ import annotations

import logging
import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers.cantonal import zh_gerichte as z  # noqa: E402

FIX = REPO / "tests" / "fixtures"
NEUHEITEN = (FIX / "zh_new_site_neuheiten_2026_excerpt.html").read_text(encoding="utf-8")
ZMP = (FIX / "zh_new_site_zmp_2026_excerpt.html").read_text(encoding="utf-8")
OLD = "https://www.gerichte-zh.ch/fileadmin/user_upload/entscheide/oeffentlich/"


class _Resp:
    def __init__(self, text):
        self.text = text


def make(tmp_path, held=(), sidecar=(), pages=None):
    (tmp_path / "zh_gerichte.jsonl").write_text("".join(i + "\n" for i in held), encoding="utf-8")
    (tmp_path / "zh_gerichte.docids.txt").write_text(
        "".join("\t".join(x) + "\n" for x in sidecar), encoding="utf-8")
    sc = z.ZHGerichteScraper(state_dir=tmp_path)
    pages = pages if pages is not None else {z.NEW_BASE + "neuheiten": NEUHEITEN,
                                             z.NEW_BASE + "zmp": ZMP}

    def get(url, **k):
        if url not in pages:
            raise RuntimeError(f"404 for {url}")
        return _Resp(pages[url])

    sc.get = get
    sc._load_docids()
    return sc


def test_neuheiten_entry():
    stubs = {s["docket_number"]: s for s in z._parse_new_list(NEUHEITEN, "neuheiten")}
    s = stubs["PS260330"]
    assert s["decision_id"] == "zh_obergericht_PS260330"
    assert s["decision_date"] == date(2026, 9, 29)
    assert s["kammer"] == "II. Zivilkammer" and s["entscheidart"] == "Verfügung"
    assert s["title"] == "Konkurseröffnung"
    assert s["pdf_url"] == z.NEW_BASE + "api/neuheiten-documents/PS260330-O1.pdf"
    assert s["source_url"] == z.NEW_BASE + "neuheiten/entscheid/PS260330-O1"
    assert s["doc_id"] == "neuheiten:PS260330-O1"
    assert any(x["court_code"] == "zh_handelsgericht" for x in stubs.values())


def test_zmp_entry_takes_docket_court_and_headnote():
    s = next(z._parse_new_list(ZMP, "zmp"))
    assert s["docket_number"] == "MJ250047-L"
    assert (s["gericht"], s["kammer"]) == ("Bezirksgericht Zürich", "Mietgericht")
    assert s["decision_id"] == "zh_mietgericht_MJ250047-L"
    assert s["decision_date"] == date(2026, 11, 30)
    assert s["gesetze"] == "OR 266g"
    assert s["leitsatz"].startswith("Die Beziehungen zwischen den Personen")


@pytest.fixture
def fetching(monkeypatch):
    monkeypatch.setattr(z, "NEW_SITE_FETCH", True)


def _held(tmp_path, pages=None):
    held = ["zh_obergericht_PS260330", "zh_obergericht_PC260025", "zh_mietgericht_MH260002-L",
            "zh_mietgericht_MJ240077-L"]
    sidecar = [("42449", "zh_obergericht_PS260330", "2026-09-29", OLD + "PS260330-O1.pdf"),
               ("42445", "zh_obergericht_PC260025", "2026-09-23", OLD + "PC260025-O2.pdf"),
               ("42478", "zh_mietgericht_MH260002-L", "2026-11-16", OLD + "ZMP_2026_Nr_18.pdf"),
               # held under another file name: recognised by docket and date
               ("41385", "zh_mietgericht_MJ240077-L", "2025-10-13", OLD + "ZMP_2026_Nr_01.pdf")]
    return make(tmp_path, held=held, sidecar=sidecar, pages=pages)


def test_only_entries_we_do_not_hold_are_yielded(tmp_path, fetching):
    sc = _held(tmp_path)
    got = [s["docket_number"] for s in sc._discover_new_site()]
    # the Handelsgericht entry of the excerpt is not seeded as held, ZMP Nr. 19 is new
    assert "MJ250047-L" in got
    assert not {"PS260330", "PC260025", "MH260002-L", "MJ240077-L"} & set(got)


def test_an_empty_or_missing_list_fails_the_run_after_the_other(tmp_path, fetching):
    sc = _held(tmp_path, pages={z.NEW_BASE + "neuheiten": "<html><body>neu gestaltet</body></html>",
                                z.NEW_BASE + "zmp": ZMP})
    got = []
    with pytest.raises(RuntimeError, match="neuheiten"):
        for s in sc._discover_new_site():
            got.append(s["docket_number"])
    assert "MJ250047-L" in got


def test_new_site_is_read_when_the_old_search_is_gone(tmp_path, monkeypatch, caplog, fetching):
    sc = _held(tmp_path)

    def gone(von, bis):
        raise RuntimeError("404 Not Found")

    monkeypatch.setattr(sc, "_fetch_window", gone)
    with caplog.at_level(logging.ERROR):
        got = [s["docket_number"] for s in sc.discover_new(since_date="2026-12-01")]
    assert "MJ250047-L" in got
    assert "failed in every window" in caplog.text


def test_by_default_new_rulings_are_reported_not_requested(tmp_path, caplog):
    """The site refuses our bot its documents (403); we do not disguise it."""
    sc = _held(tmp_path)
    with caplog.at_level(logging.WARNING):
        assert list(sc._discover_new_site()) == []
    assert "MJ250047-L (ZMP_2026_Nr_19.pdf)" in caplog.text
    assert "refuses our bot" in caplog.text
