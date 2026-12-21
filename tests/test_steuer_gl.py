"""GL Weisungen und Merkblätter (steuer_gl): offline tests on saved gl.ch
Online-Schalter category pages."""
from __future__ import annotations

import types
from pathlib import Path

from scrapers.practice.steuer_kantone import gl

FIX = Path(__file__).parent / "fixtures" / "practice"
S = gl.GlSteuerScraper


def _page(cat: str) -> bytes:
    return (FIX / f"steuer_gl_cat_{cat}.html").read_bytes()


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_gl" and S.ISSUING_AUTHORITY == "GL"


def test_child_categories():
    assert gl.child_categories(_page("2990"), "2990") == [("2991", "Weisungen"), ("2992", "Merkblätter")]
    assert gl.child_categories(_page("2991"), "2991") == []


def test_discovery_walks_categories(monkeypatch):
    monkeypatch.setattr(gl, "_ROOTS", (("2990", "Juristische Personen"),))
    s = S.__new__(S)
    monkeypatch.setattr(S, "get_ok", lambda self, url: types.SimpleNamespace(content=_page(url.rsplit("/", 1)[-1])))
    stubs = list(s.discover_documents())
    assert len(stubs) == 28
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids)
    by_type = {x["doc_type"] for x in stubs}
    assert by_type == {"weisung", "merkblatt"}
    pv = next(x for x in stubs if x["doc_number"] == "GL Merkblatt Besteuerung PV-Anlagen")
    assert pv["topics"][3:5] == ["Juristische Personen", "Merkblätter"]
    # Kept although the title names a Bescheinigung / Verordnung: it is a Weisung.
    assert any("Bescheinigung" in x["doc_number"] for x in stubs)
    assert not any(x["doc_number"].startswith("GL 0") or "_" in x["title"] for x in stubs)


def test_body_date():
    s = S.__new__(S)
    assert s.body_date("Weisung …\n\nGlarus, 17. Dezember 2019\nKantonale Steuerverwaltung") == "2019-12-17"
