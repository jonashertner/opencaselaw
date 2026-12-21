"""OW Dienstanleitungen (steuer_ow): offline parse tests on saved ow.ch pages."""
from __future__ import annotations

import json
from pathlib import Path

from scrapers.practice.steuer_kantone import ow
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = ow.OwSteuerScraper


def _stubs(i: int, fixture: str):
    listing = S.LISTINGS[i]
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, parse_listing((FIX / fixture).read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_ow" and S.ISSUING_AUTHORITY == "OW"


def test_ow_entry():
    e = ow.ow_entry("DA 07 2025 Ersatzbeschaffung")
    assert (e["number"], e["edition"], e["title"]) == ("OW DA 07", "2025", "DA 07/2025 Ersatzbeschaffung")
    assert ow.ow_entry("Merkblatt Vereinfachte Deklaration EN")["lang"] == "en"


def test_dienstanleitungen():
    s, stubs = _stubs(0, "steuer_ow_dienstanleitungen.html")
    assert len(stubs) == 16
    assert all(x["doc_number"].startswith("OW DA ") and x["doc_type"] == "weisung" for x in stubs)
    da7 = next(x for x in stubs if x["doc_number"] == "OW DA 07")
    assert da7["title"] == "DA 07/2025 Ersatzbeschaffung" and da7["date"] == "2025"
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids)


def test_merkblaetter_languages():
    s, stubs = _stubs(2, "steuer_ow_merkblaetter.html")
    assert len(stubs) == 11
    aufwand = sorted(x["language"] for x in stubs if x["doc_number"] == "OW Merkblatt Besteuerung nach dem Aufwand")
    assert aufwand == ["de", "en"]
    assert {x["doc_number"] for x in stubs} >= {"OW Merkblatt N1", "OW Merkblatt NL1"}
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids)


def test_header_articles_and_dates():
    s = S.__new__(S)
    d = json.loads((FIX / "steuer_ow_pdf_text.json").read_text())
    assert ow.head_articles(d["da_01_2025"]) == ["Art. 35 StG", "Art. 33 DBG"]
    assert ow.head_articles(d["da_11_2026"]) == ["Art. 144 StG", "Art. 157 StG"]
    assert s.body_date(d["da_01_2025"]) == "2025-12-15"
    assert s.body_date(d["da_19_2001"]) == "2001-08-31"
    assert s.body_date(d["da_11_2026"]) == "2026"                  # "vom August 2026"
