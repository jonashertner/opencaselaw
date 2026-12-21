"""BS Merkblätter (steuer_bs): offline tests on saved bs.ch listing pages."""
from __future__ import annotations

import json
from pathlib import Path

from scrapers.practice.steuer_kantone import bs
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = bs.BsSteuerScraper


def _stubs(i: int, *fixtures: str):
    listing = S.LISTINGS[i]
    s = S.__new__(S)
    links = [ln for f in fixtures for ln in parse_listing((FIX / f).read_bytes(), listing)]
    return s, list(s.stubs_from(listing, links))


def test_source_key_authority_and_crawl_delay():
    assert S.SOURCE_KEY == "steuer_bs" and S.ISSUING_AUTHORITY == "BS"
    assert S.REQUEST_DELAY >= 10


def test_np_merkblaetter_without_tariffs():
    s, stubs = _stubs(0, "steuer_bs_np.html")
    nums = {x["doc_number"]: x for x in stubs}
    assert "BS 18023 Besteuerung von Kryptowährungen und von passivem Einkommen aus Verdiensten im Internet" in nums
    assert nums["BS 18007 Versicherungsleistungen"]["date"] == "2026-01-21"
    assert not any(x in x_["pdf_url"] for x_ in stubs for x in ("-tar", "steuertarife", "spendenliste", "18000-"))
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids) == 12


def test_jp_merkblaetter_without_forms():
    s, stubs = _stubs(1, "steuer_bs_jp_p1.html", "steuer_bs_jp_p3.html")
    assert stubs and not any("-fw-" in x["pdf_url"] for x in stubs)
    nums = [x["doc_number"] for x in stubs]
    assert sum(n.startswith("BS 28012 ") for n in nums) == 4          # one code, four documents
    assert "BS 28019 Vereine ab Steuerperiode 2019" in nums            # title from the file name
    assert "BS Steuererleichterungen, ab Steuerperiode 2023" in nums   # file without a code
    en = [x for x in stubs if x["language"] == "en"]
    assert [x["doc_number"][:8] for x in en] == ["BS 28014"]
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids)


def test_bs_entry():
    code, title, date = bs.bs_entry(
        "Gewinnsteuer, ab Steuerperiode 2019 (13.05.2022) Externer Link, wird in einem neuen Tab geöffnet",
        "https://media.bs.ch/original_file/ab12/28004-mb-jp-gewinnsteuer-ab2019-v2022-cd-bf-0.pdf")
    assert (code, title, date) == ("28004", "Gewinnsteuer, ab Steuerperiode 2019", "2022-05-13")


def test_body_dates():
    s = S.__new__(S)
    d = json.loads((FIX / "steuer_bs_pdf_text.json").read_text())
    assert s.body_date(d["krypto"]) == "2026-01-07"
    assert s.body_date(d["ruling_ersetzt"]) == "2020-12-01"           # not a replaced version's date
    assert s.body_date(d["spesen_geaendert"]) == "2022-01-06"         # amendment over issue date
