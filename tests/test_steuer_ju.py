"""JU CTR practice (steuer_ju): offline parse tests on saved jura.ch pages."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import ju
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = ju.JuSteuerScraper


def _stubs(i: int, fixture: str):
    listing = S.LISTINGS[i]
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, parse_listing((FIX / fixture).read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_ju" and S.ISSUING_AUTHORITY == "JU"


def test_guides_named_without_year():
    s, stubs = _stubs(0, "steuer_ju_ctr.html")
    nums = {x["doc_number"]: x for x in stubs}
    g = nums["JU Guide pour les personnes morales"]
    assert g["edition"] == "2026" and g["doc_type"] == "wegleitung"
    assert "/Htdocs/Files/" in g["pdf_url"]
    assert nums["JU Guide complémentaire pour indépendants et agriculteurs"]["edition"] == "2025-2026"


def test_circulaires_distinct_despite_long_titles():
    s, stubs = _stubs(1, "steuer_ju_is.html")
    circ = [x for x in stubs if x["doc_number"].startswith("JU Circulaire")]
    assert len(circ) == 4
    assert all(x["doc_type"] == "kreisschreiben" for x in circ)
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids) == 6
    assert not any("AFC" in x["title"] for x in stubs)


def test_securities_instructions_editions():
    s, stubs = _stubs(2, "steuer_ju_titres.html")
    assert {x["doc_number"] for x in stubs} == {"JU Instructions sur l'estimation des titres non cotés"}
    assert {x["edition"] for x in stubs} == {"dès le 1er janvier 2008", "jusqu'au 31.12.2007"}


def test_body_date():
    s = S.__new__(S)
    head = "CANTON DU JURA\nNotice sur l'imposition à la source …\n\n   Valable dès le 1er janvier 2027\n"
    assert s.body_date(head) == "2027-01-01"
