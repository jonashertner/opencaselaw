"""Zuger Steuerbuch (steuer_zg): offline parse tests on saved API JSON."""
from __future__ import annotations

import json
from pathlib import Path

from scrapers.practice.steuer_kantone import zg

FIX = Path(__file__).parent / "fixtures" / "practice"


def _load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


def _scraper():
    s = zg.ZgSteuerbuchScraper.__new__(zg.ZgSteuerbuchScraper)
    return s


def test_source_key_and_authority():
    assert zg.ZgSteuerbuchScraper.SOURCE_KEY == "steuer_zg"
    assert zg.ZgSteuerbuchScraper.ISSUING_AUTHORITY == "ZG"


def test_toc_nodes_keep_chapter():
    nodes = zg.toc_nodes(_load("steuer_zg_toc.json"))
    numbers = [n["number"] for n in nodes]
    assert numbers[:3] == ["1", "2", "2.1"]
    n21 = next(n for n in nodes if n["number"] == "2.1")
    assert n21["chapter_title"].startswith("Erläuterungen zu § 1 ")
    assert zg.node_api_path(n21["id"]).startswith("/++api++/steuerbuch/")
    assert zg.public_url(n21["id"]).startswith("https://wissen.zg.ch/steuerbuch/")
    assert len(numbers) == len(set(numbers))


def test_chapter_paragraph_variants():
    assert zg.chapter_paragraph("Erläuterungen zu § 25 - Berufskosten") == ["§ 25 StG"]
    assert zg.chapter_paragraph("Erläuterungen zu § 18 ter - Teilbesteuerung") == ["§ 18ter StG"]
    assert zg.chapter_paragraph("Erläuterungen zu § 46 A - Unbeschränkte") == ["§ 46a StG"]
    assert zg.chapter_paragraph("Erläuterungen zu § 37ter - Liquidation") == ["§ 37ter StG"]
    assert zg.chapter_paragraph("Erläuterungen zu §§ 132 - 135 - Einspracheverfahren") == [
        "§§ 132-135 StG", "§ 132 StG"]
    assert zg.chapter_paragraph("Erläuterungen zu §§ 147 - 152 Inventaraufnahme")[0] == "§§ 147-152 StG"
    assert zg.chapter_paragraph("Einleitung") == []


def test_parse_paragraph_node():
    p = zg.parse_node(_load("steuer_zg_node_2_1.json"))
    assert p["number"] == "2.1"
    assert p["date"] == "2025-11-04"
    # Inline <strong> stays inside its sentence.
    assert "auch als unbeschränkte Steuerpflicht bezeichnet" in p["body"]
    assert p["body"].count("\n") == 1


def test_parse_table_node_keeps_rows_and_footnote():
    p = zg.parse_node(_load("steuer_zg_node_48_1_7.json"))
    body = p["body"]
    assert "Tabelle 3 - Berechnung steuerbarer Gewinn" in body
    assert "Total Verlust gemäss Jahresrechnung | – 10'000.– | – 10'000.– | – 20'000.–" in body
    assert body.rstrip().endswith("verrechnet werden können.")


def test_heading_node_without_text_is_skipped():
    assert zg.parse_node(_load("steuer_zg_node_2.json")) is None


def test_stub_shape():
    nodes = zg.toc_nodes(_load("steuer_zg_toc.json"))
    node = next(n for n in nodes if n["number"] == "2.1")
    s = _scraper()
    stub = s.stub_for(node, zg.parse_node(_load("steuer_zg_node_2_1.json")))
    assert stub["doc_number"] == "ZG StB 2.1"
    assert "§ 1 StG" in stub["topics"] and "§ 3 StG" not in stub["topics"][:3]
    assert stub["url"].startswith("https://wissen.zg.ch/steuerbuch/")
    assert stub["revision"] and stub["body_text"]
    assert s._make_doc_id(stub) == "steuer_zg_stb_2_1_de"
