"""Offline tests for the cantonal tax handbooks (scrapers/practice/steuer_kantone).

Golden fixtures in tests/fixtures/practice/steuer_<canton>_*: pages as the
cantons served them on 2026-12-20, scripts and styles stripped. Covers the
shared helpers and ZH, LU, TG, SO, AR, GR; the other cantons have their own
test_steuer_<canton>.py.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scrapers.practice.steuer_kantone import ar, common, gr, lu, so, tg, zh

FIX = Path(__file__).parent / "fixtures" / "practice"


def _scraper(cls):
    """An instance without __init__ (no output dir, no session)."""
    return cls.__new__(cls)


# --- shared helpers ---------------------------------------------------------

def test_article_refs_normalises_paragraph_and_article_forms():
    refs = common.article_refs("gemäss § 40 Abs. 1a StG und Art. 21 al. 1 let. b LIFD")
    assert sorted(refs) == ["Art. 21 al. 1 let. b LIFD", "§ 40 Abs. 1a StG"]


@pytest.mark.parametrize("title,expected", [
    ("Merkblatt über die Besteuerung von Leibrenten", "merkblatt"),
    ("Kreisschreiben Nr. 12", "kreisschreiben"),
    ("Circulaire 2024", "kreisschreiben"),
    ("Praxishinweis Photovoltaik", "mitteilung"),
    ("Information fiscale 1/2025", "mitteilung"),
    ("Directive sur les frais", "weisung"),
    ("Wegleitung zur Steuererklärung", "wegleitung"),
    ("Schuldzinsen", "weisung"),
])
def test_doc_type_from_title(title, expected):
    assert common.doc_type_from_title(title, "weisung") == expected


def test_split_edition_pulls_period_markers():
    assert common.split_edition("Liegenschaftsunterhalt (ab 2020)") == ("Liegenschaftsunterhalt", "ab 2020")
    assert common.split_edition("Ohne Ausgabe") == ("Ohne Ausgabe", "")


def test_source_key_and_authority_follow_the_canton():
    assert zh.ZhSteuerbuchScraper.SOURCE_KEY == "steuer_zh"
    assert zh.ZhSteuerbuchScraper.ISSUING_AUTHORITY == "ZH"
    assert gr.GrSteuerScraper.SOURCE_KEY == "steuer_gr"


def test_doc_id_drops_canton_prefix_and_keeps_edition_and_language():
    s = _scraper(ar.ArSteuerScraper)
    stub = s.make_stub(title="Liegenschaften", doc_number="AR Merkblatt 03 (1)", url="https://ar.ch/x",
                       pdf_url="https://ar.ch/x.pdf", edition="ab 2020")
    assert s._make_doc_id(stub) == "steuer_ar_merkblatt_03_1_ab_2020_de"
    assert stub["revision"] == "https://ar.ch/x.pdf|"


def test_body_date_overrides_listing_date():
    s = _scraper(ar.ArSteuerScraper)
    assert s.body_date("Merkblatt 03\nvom 17. Juni 2025\nText") == "2025-06-17"


# --- ZH ---------------------------------------------------------------------

def test_zh_flex_rows_skip_unnumbered_statutes():
    rows = zh.flex_rows(json.loads((FIX / "steuer_zh_flex_page1.json").read_text()))
    assert len(rows) == 21
    assert rows[0]["number"] == "2.1"
    assert rows[0]["date"] == "2025-12-15"
    assert rows[0]["url"].startswith("https://www.zh.ch/de/steuern-finanzen/steuern/treuhaender/steuerbuch/")
    assert all(zh._NUM.match(r["number"]) for r in rows)


def test_zh_entry_current_and_older_versions():
    entry = zh.parse_entry((FIX / "steuer_zh_entry_30_8.html").read_bytes())
    assert entry["meta"]["ZStB-Nummer"] == "30.8"
    assert entry["meta"]["Erlassdatum"] == "4. September 2025"
    assert entry["current"]["pdf_url"].endswith("/zstb-nr-30-8.pdf")
    assert len(entry["older"]) == 1
    assert entry["older"][0]["until"] == "3. September 2025"

    s = _scraper(zh.ZhSteuerbuchScraper)
    row = {"number": "30.8", "title": "x", "theme": "Natürliche Personen", "date": "",
           "url": "https://www.zh.ch/de/x/zstb-30-8.html"}
    stubs = list(s.stubs_for(row, entry))
    assert [st["doc_number"] for st in stubs] == ["ZStB Nr. 30.8", "ZStB Nr. 30.8"]
    cur, old = stubs
    assert cur["date"] == "2025-09-04"
    assert cur["doc_type"] == "mitteilung"            # "(Praxishinweis)"
    assert "§ 30 StG" in cur["topics"]
    assert "nicht mehr in Kraft" in old["topics"]
    ids = {s._make_doc_id(st) for st in stubs}
    assert ids == {"steuer_zh_zstb_nr_30_8_de", "steuer_zh_zstb_nr_30_8_bis_3_september_2025_de"}


# --- LU ---------------------------------------------------------------------

def test_lu_sitemap_keeps_entry_depth_only():
    urls = lu.entry_urls((FIX / "steuer_lu_sitemap.xml").read_text())
    assert urls and all(u.count("/") >= 5 for u in urls)
    assert "https://steuerbuch.lu.ch/band1" not in urls


def test_lu_entry_number_date_body_and_paragraph_topic():
    parsed = lu.parse_entry((FIX / "steuer_lu_entry.html").read_bytes())
    assert parsed["date"] == "2024-01-01"
    assert parsed["body"].startswith("1. Allgemeines")
    assert lu.doc_number(parsed) == ("LU StB Bd. 1 Weisungen StG § 40 Nr. 1", "Schuldzinsen")
    s = _scraper(lu.LuSteuerbuchScraper)
    stub = s.stub_for("https://steuerbuch.lu.ch/band1/x/schuldzinsen", parsed)
    assert "§ 40 StG" in stub["topics"]
    assert stub["body_text"] == parsed["body"]
    assert s._make_doc_id(stub) == "steuer_lu_stb_bd_1_weisungen_stg_40_nr_1_de"


# --- TG ---------------------------------------------------------------------

def test_tg_takes_newest_snapshot_entries_only():
    snap, urls = tg.latest_entries((FIX / "steuer_tg_sitemap.xml").read_text())
    assert snap == "2026-09"
    assert len(urls) == 8
    assert all("/2026-09/" in u for u in urls)
    assert sum("entfallen-stp-" in u for u in urls) == 2


def test_tg_entry_number_and_body_without_older_versions_table():
    parsed = tg.parse_entry((FIX / "steuer_tg_entry.html").read_bytes())
    assert parsed["number"] == "StP 10 Nr. 1"
    assert parsed["title"] == "Progressionsvorbehalt"
    assert not parsed["withdrawn"]
    assert "Ältere Versionen" not in parsed["body"]
    s = _scraper(tg.TgSteuerpraxisScraper)
    stub = s.stub_for("https://steuerpraxis.tg.ch/steuerpraxis/2026-09/stp-10-nr-1", "2026-09", parsed)
    assert stub["doc_number"] == "TG StP 10 Nr. 1"
    assert "§ 10 StG" in stub["topics"] and "Stand 2026-09" in stub["topics"]
    assert s._make_doc_id(stub) == "steuer_tg_stp_10_nr_1_de"


def test_tg_lower_case_stp_heading_is_normalised():
    # 2026-09 prints "Stp 76 Nr. 1"; the first harvest crashed on it.
    html = (FIX / "steuer_tg_entry.html").read_text().replace("StP 10 Nr. 1", "Stp 10 Nr. 1")
    parsed = tg.parse_entry(html)
    assert parsed["number"] == "StP 10 Nr. 1"
    stub = _scraper(tg.TgSteuerpraxisScraper).stub_for("https://x/stp-10-nr-1", "2026-09", parsed)
    assert "§ 10 StG" in stub["topics"]


# --- SO ---------------------------------------------------------------------

def test_so_links_and_entry_pattern():
    found = so.links((FIX / "steuer_so_root.html").read_bytes())
    assert so.ROOT in found
    assert all(u.startswith("https://steuerbuch.so.ch/steuern/") for u in found)
    assert so.is_entry("https://steuerbuch.so.ch/steuern/einkommenssteuer/x/48-nr-1/")
    assert so.is_entry("https://steuerbuch.so.ch/steuern/einzelfragen/einzelfragen-nr-3/")
    assert not so.is_entry("https://steuerbuch.so.ch/steuern/einkommenssteuer/")


def test_so_entry_pdf_version_date():
    parsed = so.parse_entry((FIX / "steuer_so_entry.html").read_bytes())
    assert parsed["number"] == "§ 48 Nr. 1"
    assert parsed["date"] == "2017-09-26"
    assert parsed["pdf_url"].endswith("/048-01_2017-09-26.pdf")
    s = _scraper(so.SoSteuerbuchScraper)
    stub = s.stub_for("https://steuerbuch.so.ch/steuern/einkommenssteuer/x/48-nr-1/", parsed)
    assert stub["doc_number"] == "SO StB § 48 Nr. 1"
    assert "§ 48 StG" in stub["topics"]


# --- AR ---------------------------------------------------------------------

def _listing_stubs(cls, fixture):
    s = _scraper(cls)
    listing = cls.LISTINGS[0]
    links = common.parse_listing((FIX / fixture).read_bytes(), listing)
    return s, list(s.stubs_from(listing, links))


def test_ar_listing_numbers_and_editions_unique():
    s = _scraper(ar.ArSteuerScraper)
    stubs = []
    links = common.parse_listing((FIX / "steuer_ar_listing.html").read_bytes(), ar.ArSteuerScraper.LISTINGS[0])
    assert len(links) >= 40
    assert not any("Fragebogen" in ln["href"] or "Fragebogen" in ln["title"] for ln in links)
    stubs = list(s.stubs_from(ar.ArSteuerScraper.LISTINGS[0], links))
    numbers = {st["doc_number"] for st in stubs}
    assert any(n.startswith("AR Merkblatt ") for n in numbers)
    assert any(n.startswith("AR Staatssteuerkommission ") for n in numbers)
    # discover_documents' disambiguation is what makes ids unique; replay it.
    s.discover = lambda: iter(stubs)
    ids = [s._make_doc_id(st) for st in s.discover_documents()]
    assert len(ids) == len(set(ids))


# --- GR ---------------------------------------------------------------------

def test_gr_listing_code_numbers_and_article_topics():
    listing = gr.GrSteuerScraper.LISTINGS[2]          # Grundstückgewinnsteuer
    assert listing.url.endswith("/grundstueckgewinnsteuer.aspx")
    links = common.parse_listing((FIX / "steuer_gr_ggst.html").read_bytes(), listing)
    s = _scraper(gr.GrSteuerScraper)
    stubs = {st["doc_number"]: st for st in s.stubs_from(listing, links)}
    assert len(stubs) == 14
    assert "GR Praxisfestlegung 044-01-a-01" in stubs
    assert "Art. 44 Abs.1 StG" in stubs["GR Praxisfestlegung 044-01-a-01"]["topics"]
    assert "GR Korrektursätze für die Geldentwertung" in stubs      # named file, no code


def test_gr_code_accepts_two_and_three_digit_files():
    s = _scraper(gr.GrSteuerScraper)
    assert s.number("x", "https://www.gr.ch/x/02-01.pdf", "")[0] == "GR Praxisfestlegung 02-01"
    assert s.number("x", "https://www.gr.ch/x/022-01-a-01-i.pdf", "")[0] == "GR Praxisfestlegung 022-01-a-01"
    assert s.number("x", "https://www.gr.ch/x/105b-02.pdf", "")[0] == "GR Praxisfestlegung 105b-02"
    assert gr.GrSteuerScraper.LISTINGS[-1].include.endswith(r"-i\.pdf$")


def test_so_entry_with_unlabelled_pdf_takes_breadcrumb_number_and_file_date():
    parsed = so.parse_entry((FIX / "steuer_so_entry_unlabelled.html").read_bytes())
    assert parsed["number"] == "§ 48 Nr. 3"
    assert parsed["date"] == "2017-10-26"
    assert parsed["pdf_url"].endswith("/048-03_2017-10-26.pdf")


def test_so_chapter_in_preparation_is_skipped():
    assert so.parse_entry((FIX / "steuer_so_entry_empty.html").read_bytes()) is None


def test_long_numbers_get_distinct_ids():
    a = "Circulaire concernant la taxation des collectivités et établissements de droit privé"
    b = "Circulaire concernant la taxation des collectivités et établissements de droit public"
    assert common.id_slug(a) != common.id_slug(b)
    assert len(common.id_slug(a)) <= 69
    assert common.id_slug("StB 39 Nr. 7") == "stb_39_nr_7"


def test_zh_body_date_reads_the_parenthesised_issue_date():
    s = _scraper(zh.ZhSteuerbuchScraper)
    head = "Nr. 3.1\nMerkblatt … nach dem neuen Steuergesetz vom 8. Juni 1997\n(vom 24. November 1999)\nA."
    assert s.body_date(head) == "1999-11-24"


def test_lu_numbers_with_two_paragraphs_and_pointer_entries():
    parsed = {"band": "Band 1", "section": "Weisungen StG: Allgemeine Bestimmungen",
              "entry": "§ 10 / 110 Nr. 1: Hypothekargläubiger", "h1": ""}
    assert lu.doc_number(parsed) == ("LU StB Bd. 1 Weisungen StG § 10 / 110 Nr. 1", "Hypothekargläubiger")
    assert lu._POINTER.match("siehe steuern.lu.ch (Publikationen > Steuereinheiten / Tarife)")
