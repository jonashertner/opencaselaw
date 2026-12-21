"""VS directives de taxation (steuer_vs): offline parse tests on the index pages."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import vs
from scrapers.practice.steuer_kantone.common import parse_listing

FIX = Path(__file__).parent / "fixtures" / "practice"
S = vs.VsSteuerScraper


def _stubs(i: int, fixture: str):
    listing = S.LISTINGS[i]
    s = S.__new__(S)
    return s, list(s.stubs_from(listing, parse_listing((FIX / fixture).read_bytes(), listing)))


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_vs" and S.ISSUING_AUTHORITY == "VS"


def test_numbered_series_both_languages():
    s, fr_ = _stubs(0, "steuer_vs_directives_fr.html")
    _, de_ = _stubs(1, "steuer_vs_directives_de.html")
    assert len(fr_) == 63 and len(de_) == 64
    f = next(x for x in fr_ if x["doc_number"] == "VS Directive 1.02")
    d = next(x for x in de_ if x["doc_number"] == "VS Directive 1.02")
    assert f["title"] == "Rachat fictif" and f["language"] == "fr"
    assert d["title"] == "Liquidationsgewinn / Fiktiver Einkauf" and d["language"] == "de"
    assert s._make_doc_id(f) == "steuer_vs_directive_1_02_fr"
    assert s._make_doc_id(d) == "steuer_vs_directive_1_02_de"
    assert any(x["doc_number"] == "VS Directive 1.05a" for x in fr_)
    assert len({s._make_doc_id(x) for x in fr_ + de_}) == 127


def test_old_versions_editions():
    s, stubs = _stubs(2, "steuer_vs_anciennes.html")
    dipp = [x for x in stubs if x["doc_number"] == "VS DIPP"]
    assert {x["edition"] for x in dipp} >= {"2004", "2010"}
    assert all(x["doc_type"] == "wegleitung" for x in stubs)


def test_body_date_at_end():
    s = S.__new__(S)
    assert s.body_date("…\n5. Entrée en vigueur\n\nSion, le 15 décembre 2026") == "2026-12-15"
    assert s.body_date("Sitten, 15. Dezember 2026") == "2026-12-15"
