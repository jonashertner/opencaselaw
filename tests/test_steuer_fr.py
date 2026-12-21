"""FR SCC practice (steuer_fr): offline parse tests on saved fr.ch topic pages."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import fr
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = fr.FrSteuerScraper


def _stubs(path_part: str, fixture: str):
    listing = next(x for x in S.LISTINGS if path_part in x.url)
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, parse_listing((FIX / fixture).read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_fr" and S.ISSUING_AUTHORITY == "FR"


def test_forms_dropped_practice_kept():
    s, stubs = _stubs("themes-particuliers", "steuer_fr_pp_themes.html")
    titles = [x["title"] for x in stubs]
    assert "Gains de loterie" in titles            # size suffix "PDF, 143.23k" stripped
    assert not any("Procuration" in t for t in titles)
    assert len(stubs) == 5
    g = next(x for x in stubs if x["title"] == "Gains de loterie")
    assert g["doc_number"] == "FR Gains de loterie"
    assert g["pdf_url"] == "https://www.fr.ch/document/401471"
    assert g["language"] == "fr" and "Personnes physiques" in g["topics"]


def test_editions_side_by_side():
    s, stubs = _stubs("personnes-morales", "steuer_fr_pm_docs.html")
    assert [x["doc_number"] for x in stubs] == ["FR Instructions générales PM"] * 4
    assert [x["edition"] for x in stubs] == ["2026", "2025", "2024", "2023"]
    assert len({s._make_doc_id(x) for x in stubs}) == 4


def test_source_tax_instruction_editions():
    s, stubs = _stubs("debiteurs", "steuer_fr_dpi.html")
    inst = [x for x in stubs if x["doc_number"] == "FR Instructions impôt à la source"]
    assert {x["edition"] for x in inst} == {
        "dès 2027", "2025-2026", "dès 01.01.2024", "valable du 01.01.2022 au 31.12.2023"}
    # Federal AFC notices on the same page are not the canton's.
    assert not any("AFC" in x["title"] for x in stubs)


def test_long_titles_get_distinct_ids():
    s = S.__new__(S)
    a = s.make_stub(title="t", doc_number="FR " + "Assujettissement inférieur à une année " * 3 + "A", url="u")
    b = s.make_stub(title="t", doc_number="FR " + "Assujettissement inférieur à une année " * 3 + "B", url="u")
    assert s._make_doc_id(a) != s._make_doc_id(b)
    assert len(s._make_doc_id(a)) <= 100


def test_body_date_anywhere():
    s = S.__new__(S)
    text = "Pratique applicable …\n" + "x\n" * 2000 + "Dernière adaptation : 11 octobre 2023\n"
    assert s.body_date(text) == "2023-10-11"
    assert s.body_date("Instructions … Valable à partir du 01.01.2027") == "2027-01-01"
