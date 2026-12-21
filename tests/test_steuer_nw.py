"""NW Steuerpraxis (steuer_nw): offline parse tests on saved steuern-nw.ch pages."""
from __future__ import annotations

import json
from pathlib import Path

from scrapers.practice.steuer_kantone import nw
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = nw.NwSteuerScraper


def _stubs(i: int, fixture: str):
    listing = S.LISTINGS[i]
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, parse_listing((FIX / fixture).read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_nw" and S.ISSUING_AUTHORITY == "NW"


def test_steuerpraxis_numbers():
    s, stubs = _stubs(0, "steuer_nw_np.html")
    nums = {x["doc_number"]: x for x in stubs}
    assert len(stubs) == 15
    assert nums["NW StP 181"]["title"] == "Akteneinsicht"
    assert nums["NW StP 153"]["doc_type"] == "merkblatt"
    assert "NW Richtlinie Pauschalspesen" in nums                 # no "NW NW" doubling
    assert not any("Zins" in x["pdf_url"] for x in stubs)          # interest-rate tables left out
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids)


def test_quellensteuer_only_guides():
    _s, stubs = _stubs(3, "steuer_nw_quellensteuer.html")
    assert [x["doc_number"] for x in stubs] == [
        "NW Informationen zum Quellensteuerverfahren ab 2027",
        "NW Wegleitung zur Quellensteuer",
        "NW Zusatzabkommen CH-FR Merkblatt",
    ]
    assert "|" not in stubs[1]["title"]


def test_body_dates():
    s = S.__new__(S)
    d = json.loads((FIX / "steuer_nw_pdf_text.json").read_text())
    assert s.body_date(d["steuer_nw_stp_181_de"]) == "2013-05-16"
    assert s.body_date(d["steuer_nw_ausk_nfte_aus_steuerakten_de"]) == "2020-06-02"
    assert s.body_date(d["steuer_nw_stp_153_de"]) == "2011-01-01"     # "Aktualisiert per" wins
