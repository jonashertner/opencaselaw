"""GE AFC practice (steuer_ge): offline parse tests on saved register pages."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import ge

FIX = Path(__file__).parent / "fixtures" / "practice"


def _results(name: str):
    return ge.parse_results((FIX / name).read_bytes())


def _scraper():
    return ge.GeSteuerScraper.__new__(ge.GeSteuerScraper)


def test_source_key_and_authority():
    assert ge.GeSteuerScraper.SOURCE_KEY == "steuer_ge"
    assert ge.GeSteuerScraper.ISSUING_AUTHORITY == "GE"


def test_parse_results_counts_and_fields():
    total, items = _results("steuer_ge_search_information.html")
    assert total == 42 and len(items) == 42
    first = next(r for r in items if r["title"].startswith("Information fiscale 2/2025"))
    assert first["href"].startswith("https://www.ge.ch/document/information-fiscale-")
    assert first["title"].startswith("Information fiscale 2/2025")
    assert first["date"] == "2025-06-09"
    # News items (/actualite/) are not documents.
    _, notices = _results("steuer_ge_search_notice.html")
    assert all("/document/" in r["href"] for r in notices)


def test_classify_series():
    c = ge.classify
    assert c("Information fiscale 1/2025 - Impôt sur les bénéfices") == (
        "GE Information fiscale 1/2025", "", "mitteilung")
    assert c("Notice 2/2007 sur l’estimation de la pension")[0] == "GE Notice 2/2007"
    assert c("Circulaire n°22 CSI - Estimation des immeubles")[:3] == (
        "GE Circulaire n° 22", "", "kreisschreiben")
    assert c("Directives concernant l’imposition à la source 2026") == (
        "GE Directives concernant l'imposition à la source", "2026", "weisung")
    prev = "GE Directives concernant l'imposition à la source des prestations de prévoyance"
    assert c("Directives 2027 concernant l'imposition à la source des prestations de prévoyance "
             "versées à des personnes domiciliées à l'étranger") == (prev, "2027", "weisung")
    assert c("Instructions concernant l'imposition à la source des prestations de prévoyance 2017") == (
        prev, "2017", "weisung")
    for title in ("Lettre d'information 2019 aux employé-e-s soumis-e-s",
                  "Circulaire n° 12 du 8 juillet 1994 de l’Administration fédérale des contributions",
                  "Statistiques cantonales", "Informations pratiques d’août 2010",
                  "Guide fiscal 2022 pour les particuliers"):
        assert c(title) is None, title


def test_doc_ids_unique_and_editions_kept():
    s = _scraper()
    ids, numbers = set(), {}
    for fx in ("steuer_ge_search_information.html", "steuer_ge_search_directive.html",
               "steuer_ge_search_notice.html"):
        for r in _results(fx)[1]:
            cls = ge.classify(r["title"])
            if cls is None:
                continue
            stub = s.stub_for(r, cls, "https://www.ge.ch/document/1/telecharger")
            did = s._make_doc_id(stub)
            assert did not in ids, did
            ids.add(did)
            numbers.setdefault(stub["doc_number"], []).append(stub.get("edition", ""))
            assert stub["language"] == "fr"
    src = numbers["GE Directives concernant l'imposition à la source"]
    assert "2014" in src and "2027" in src
    assert "steuer_ge_directives_concernant_l_imposition_la_source_2027_fr" in ids
    assert "steuer_ge_information_fiscale_1_2025_fr" in ids


def test_pdf_link_on_document_page():
    html = (FIX / "steuer_ge_document.html").read_bytes()
    assert ge.pdf_link(html, "") == "https://www.ge.ch/document/38336/telecharger"


def test_body_date_dateline():
    s = _scraper()
    body = "AFC • Hôtel des Finances\nGenève, le 9 juin 2025\nInformation N° 2/2025"
    assert s.body_date(body) == "2025-06-09"
    assert s.body_date("Genève, le 1er février 2021") == "2021-02-01"


def test_pdf_link_annexe_file_form():
    # The yearly source-tax directives link /document/<nid>/annexe/file/<fid>
    # (and a getax.ch web edition, which is not the document).
    html = (FIX / "steuer_ge_document_annexe.html").read_bytes()
    assert ge.pdf_link(html, "") == "https://www.ge.ch/document/30554/annexe/file/194204"


def test_estv_ks_45_republished_by_ge_is_left_out():
    from scrapers.practice.steuer_kantone import ge
    assert ge._EXCLUDE.search("Circulaire n°45 sur l'imposition à la source du revenu de l'activité lucrative")
    assert not ge._EXCLUDE.search("Circulaire n°35 sur la procédure dans le cas de personnes imposées à la source")
