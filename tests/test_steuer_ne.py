"""NE SCCO practice (steuer_ne): offline parse tests on saved ne.ch pages."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import ne

FIX = Path(__file__).parent / "fixtures" / "practice"
S = ne.NeSteuerScraper


def _links(fixture: str):
    return ne.page_links((FIX / fixture).read_bytes(), "https://www.ne.ch/themes/impots/x")


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_ne" and S.ISSUING_AUTHORITY == "NE"


def test_titles_from_aria_label_and_afc_dropped():
    docs, pages = _links("steuer_ne_is.html")
    titles = [d["title"] for d in docs]
    assert "Directives sur l'application des principes de l'impôt à la source pour les travailleurs étrangers" in titles
    assert all(d["titled"] for d in docs)
    assert not any("AFC" in d["href"] for d in docs)
    assert all(p.startswith("https://www.ne.ch/themes/impots") for p in pages)


def test_long_titles_stay_distinct():
    docs, _ = _links("steuer_ne_is.html")
    s = S.__new__(S)
    stubs = [s.stub_for(d, "u") for d in docs]
    assert len({x["doc_number"] for x in stubs}) == len(stubs) == 6
    assert len({s._make_doc_id(x) for x in stubs}) == 6


def test_code_and_edition_from_file_name():
    s = S.__new__(S)
    assert S.number("x", "/files/2025-06/SCCO_I754_InstructionsGenerales_PP_2024.pdf") == ("NE I754", "2024")
    assert S.number("x", "/files/2025-07/SCCO_I759_InstructionsGeneralesIntermediaires_PP_2024_0.pdf") == ("NE I759", "2024")
    assert S.number("x", "/files/2025-06/SCCO_7596_CirculaireRbtFraisVehicule_PP_PM_Des2022.pdf") == ("NE 7596", "dès 2022")
    assert S.number("Notice spéciale pour la déduction des frais d'entretien - Applicable dès la taxation 2009",
                    "/files/2026-03/SCCO_NoticeFraisEntretien2009_IGI.pdf") == (
        "NE Notice spéciale pour la déduction des frais d'entretien", "dès 2009")
    # The current file has no year: its upload folder dates it.
    cur = s.stub_for({"href": "https://www.ne.ch/sites/default/files/2025-10/SCCO_I754_InstructionsGenerales_PP.pdf",
                      "title": "Instructions générales personnes physiques"}, "u")
    assert cur["doc_number"] == "NE I754" and cur["date"] == "2025" and "edition" not in cur
    assert s._make_doc_id(cur) == "steuer_ne_i754_fr"


def test_inline_link_gets_file_name_title():
    docs, _ = _links("steuer_ne_capital.html")
    tele = next(d for d in docs if "Teletravail" in d["href"])
    assert tele["title"] == "Teletravail" and tele["titled"] is False


def test_pm_page_editions():
    docs, _ = _links("steuer_ne_pm.html")
    s = S.__new__(S)
    stubs = [s.stub_for(d, "u") for d in docs]
    d7569 = sorted(x["edition"] for x in stubs if x["doc_number"] == "NE D7569")
    assert d7569 == ["2022", "2023", "2024", "2025"]
    assert all(x["language"] == "fr" for x in stubs)
