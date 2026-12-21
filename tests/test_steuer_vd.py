"""VD ACI directives (steuer_vd): offline parse tests on the saved hub page."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import vd
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = vd.VdSteuerScraper


def _stubs():
    listing = S.LISTINGS[0]
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, parse_listing((FIX / "steuer_vd_hub.html").read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_vd" and S.ISSUING_AUTHORITY == "VD"


def test_only_practice_documents():
    s, stubs = _stubs()
    assert len(stubs) == 48
    titles = " ".join(x["title"] for x in stubs)
    for form in ("Questionnaire", "Liste récapitulative", "Barème sur le revenu", "Loi annuelle", "AVIS DE DROIT"):
        assert form not in titles
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids)


def test_form_number_and_tax_year_edition():
    s, stubs = _stubs()
    ig = [x for x in stubs if x["doc_number"] == "VD 21001"]
    assert {x["edition"] for x in ig} == {"2022", "2023", "2024", "2025"}
    assert s._make_doc_id(next(x for x in ig if x["edition"] == "2025")) == "steuer_vd_21001_2025_fr"
    d = next(x for x in stubs if x["doc_number"] == "VD 21565")
    assert d["title"] == "Directives - 21565" and d["doc_type"] == "weisung"
    assert d["pdf_url"].endswith("/aci/fichiers_pdf/21565_Directives_IS.pdf")


def test_circulaires_by_file_name():
    _, stubs = _stubs()
    c = next(x for x in stubs if x["title"] == "Amortissements et provisions")
    assert c["pdf_url"].endswith("Circulaire_amortissements.pdf")


def test_body_date_dateline():
    s = S.__new__(S)
    tail = "x\n" * 3000 + "Administration cantonale des impôts\n        Lausanne, janvier 2026\nAnnexes :"
    assert s.body_date(tail) == "2026"
    assert s.body_date("Lausanne, le 12 mars 2024") == "2024-03-12"
    assert s.body_date("Route de Berne 46, 1014 Lausanne") == ""
