"""TI circolari / comunicazioni di prassi (steuer_ti): offline parse tests."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import ti
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = ti.TiSteuerScraper


def _stubs(i: int, fixture: str):
    listing = S.LISTINGS[i]
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, parse_listing((FIX / fixture).read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_ti"
    assert S.ISSUING_AUTHORITY == "TI"


def test_circolari_series_and_edition():
    s, stubs = _stubs(0, "steuer_ti_circolari.html")
    assert len(stubs) == 18
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids)
    c26 = next(x for x in stubs if x["doc_number"] == "TI Circolare n. 26")
    assert c26["edition"] == "2023" and c26["date"] == "2023"
    assert c26["title"] == "Circolare n. 26/2023 Deposito"
    assert "Sostituisce la circolare n. 26/2020" in c26["topics"]
    assert c26["doc_type"] == "kreisschreiben" and c26["language"] == "it"
    assert s._make_doc_id(c26) == "steuer_ti_circolare_n_26_2023_it"
    assert c26["pdf_url"] == "https://www4.ti.ch/fileadmin/DFE/DC/DOC-CIRC/2023-26_Deposito.pdf"


def test_circolari_article_topics():
    _, stubs = _stubs(0, "steuer_ti_circolari.html")
    c3 = next(x for x in stubs if x["doc_number"] == "TI Circolare n. 3")
    assert {"Art. 37 LT", "Art. 38 LT"} <= set(c3["topics"])


def test_prassi_named_by_date():
    s, stubs = _stubs(1, "steuer_ti_prassi.html")
    assert len(stubs) == 8
    p = next(x for x in stubs if x["date"] == "2018-06-18")
    assert p["doc_number"] == "TI Prassi 2018-06-18"
    assert p["title"] == "Applicazione nuovo art. 49a LT"
    assert "Art. 49a LT" in p["topics"] and "Comunicazioni della prassi" in p["topics"]
    assert p["doc_type"] == "mitteilung"


def test_body_date_running_header():
    s = S.__new__(S)
    head = ("Repubblica e Cantone Ticino\nDivisione delle contribuzioni      01.01.2023\n"
            "CIRCOLARE N. 26/2023\nSostituisce la Circolare N. 26/2020 del 1° settembre 2020")
    assert s.body_date(head) == "2023-01-01"
    assert s.body_date("DIVISIONE DELLE CONTRIBUZIONI Bellinzona, gennaio 2003") == ""
