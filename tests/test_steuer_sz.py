"""SZ Schwyzer Steuerbuch (steuer_sz): offline parse tests on saved sz.ch pages."""
from __future__ import annotations

import json
from pathlib import Path

from scrapers.practice.steuer_kantone import sz

FIX = Path(__file__).parent / "fixtures" / "practice"
S = sz.SzSteuerScraper


def _stubs(i: int, fixture: str):
    listing = S.LISTINGS[i]
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, sz.parse_sz_listing((FIX / fixture).read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_sz" and S.ISSUING_AUTHORITY == "SZ"


def test_steuerbuch_weisungen_numbered_from_file_name():
    _s, stubs = _stubs(0, "steuer_sz_steuerrecht.html")
    nums = [x["doc_number"] for x in stubs]
    assert len(nums) == 12 and all(n.startswith("SZ StB ") for n in nums)
    assert "SZ StB 60.30" in nums and "SZ StB 90.10" not in nums      # tariff left out
    x = next(x for x in stubs if x["doc_number"] == "SZ StB 60.30")
    assert x["title"] == "Akteneinsicht und Amtshilfe" and x["doc_type"] == "weisung"
    assert "Steuerverfahren und Steuerbezug" in x["topics"]


def test_merkblatt_codes_and_editions():
    s, stubs = _stubs(1, "steuer_sz_steuerwissen_np.html")
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids) == 39
    me16 = sorted(x["edition"] for x in stubs if x["doc_number"] == "SZ Merkblatt ME-NP-16")
    assert me16 == ["d", "e"]
    kinder = [x["title"] for x in stubs if "Kinderdrittbetreuung" in x["doc_number"]]
    assert "Kinder: Abzug ab 2026" in kinder                       # heading names a bare link
    assert not any("Steuererklaerung_fuer" in x["pdf_url"] for x in stubs)


def test_quellensteuer_versions_kept_apart():
    s, stubs = _stubs(4, "steuer_sz_quellensteuer.html")
    wl = [x for x in stubs if x["doc_number"] == "SZ Wegleitung zur Quellenbesteuerung mit Rechenbeispielen"]
    assert {x["edition"] for x in wl} == {"Stand 1 Januar 2025", "Stand 1 Januar 2026", "Stand 1 Januar 2027"}
    assert all(not t.isdigit() for x in stubs for t in x["topics"])  # year headings are no topic
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids) == 18


def test_body_dates():
    s = S.__new__(S)
    d = json.loads((FIX / "steuer_sz_pdf_text.json").read_text())
    assert s.body_date(d["weisung"]["head"]) == "2023-07-04"
    assert s.body_date(d["merkblatt_vom"]["head"]) == "2007-01-30"
    # Law dates in the head ("Steuergesetz vom 9. Februar 2000") are not the
    # issue date; the sign-off at the end is.
    signed = d["merkblatt_signed"]
    assert s.body_date(signed["head"]) == ""
    assert s.body_date(signed["head"] + "\n" + signed["tail"]) == "2024-03-21"
