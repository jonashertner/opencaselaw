"""St. Galler Steuerbuch (steuer_sg): offline parse tests on saved pages."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import sg

FIX = Path(__file__).parent / "fixtures" / "practice"


def _scraper():
    return sg.SgSteuerbuchScraper.__new__(sg.SgSteuerbuchScraper)


def test_source_key_and_authority():
    assert sg.SgSteuerbuchScraper.SOURCE_KEY == "steuer_sg"
    assert sg.SgSteuerbuchScraper.ISSUING_AUTHORITY == "SG"


def test_norm_number():
    assert sg.norm_number("StB 039 Nr. 7") == ("StB 39 Nr. 7", "Art. 39 StG")
    assert sg.norm_number("StB 012bis Nr. 1") == ("StB 12bis Nr. 1", "Art. 12bis StG")
    assert sg.norm_number("Inhaltsverzeichnis") is None
    assert sg.norm_number("A") is None


def test_parse_toc_all_chapters_no_front_matter():
    entries = sg.parse_toc((FIX / "steuer_sg_inhaltsverzeichnis.html").read_bytes())
    assert len(entries) == 243
    assert len({e["number"] for e in entries}) == len(entries)
    e = next(x for x in entries if x["number"] == "StB 39 Nr. 7")
    assert e["title"] == "Expatriates"
    assert e["chapter"] == "Art. 29 - 52 StG - Einkommenssteuer"
    assert e["href"].startswith("https://www.sg.ch/content/dam/sgch/steuern-finanzen/steuern/steuerbuch/")
    assert e["href"].endswith("039_7.pdf")
    assert not any("Organigramm" in x["title"] for x in entries)


def test_parse_archive():
    rows = sg.parse_archive((FIX / "steuer_sg_archiv.html").read_bytes())
    assert len(rows) == 12
    r = rows[0]
    assert r["number"] == "StB 33 Nr. 2" and r["date"] == "01.07.2021"
    assert "aufgehoben" in r["note"] and r["href"].endswith("/archiv/033_2.pdf")


def test_stubs_doc_ids_unique():
    s = _scraper()
    ids = set()
    for e in sg.parse_toc((FIX / "steuer_sg_inhaltsverzeichnis.html").read_bytes()):
        stub = s.make_stub(title=e["title"], doc_number=f"SG {e['number']}", url=sg.TOC,
                           pdf_url=e["href"], topics=[e["chapter"], e["article"]])
        did = s._make_doc_id(stub)
        assert did not in ids
        ids.add(did)
    assert "steuer_sg_stb_39_nr_7_de" in ids
    for r in sg.parse_archive((FIX / "steuer_sg_archiv.html").read_bytes()):
        stub = s.make_stub(title=r["number"], doc_number=f"SG {r['number']}", url=sg.ARCHIVE,
                           pdf_url=r["href"], edition="aufgehoben")
        did = s._make_doc_id(stub)
        assert did.endswith("_aufgehoben_de") and did not in ids
        ids.add(did)


def test_pdf_head_stand_and_title():
    text = (FIX / "steuer_sg_039_7.txt").read_text()
    assert _scraper().body_date(text) == "2011-07-01"      # not "ersetzt 01.09.2003"
    assert sg.head_title(text) == "Expatriates"
