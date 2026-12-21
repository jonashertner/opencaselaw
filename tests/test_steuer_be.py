"""BE TaxInfo (steuer_be): offline parse tests on saved Phonemos pages."""
from __future__ import annotations

from pathlib import Path

from scrapers.practice.steuer_kantone import be

FIX = Path(__file__).parent / "fixtures" / "practice"
KRYPTO = "8d643a65-c059-4d5e-9933-86e1cd87559c"


def _read(name: str) -> bytes:
    return (FIX / name).read_bytes()


def _scraper():
    return be.BeTaxInfoScraper.__new__(be.BeTaxInfoScraper)


def test_source_key_and_authority():
    assert be.BeTaxInfoScraper.SOURCE_KEY == "steuer_be"
    assert be.BeTaxInfoScraper.ISSUING_AUTHORITY == "BE"


def test_page_url_always_names_language():
    assert be.page_url(KRYPTO, "de").endswith(f"/taxinfo/{KRYPTO}?lang=de")
    assert be.page_url(KRYPTO, "fr").endswith("?lang=fr")


def test_nav_links_chapters_and_forms():
    nav = be.nav_links(_read("steuer_be_root.html"))
    assert len(nav["chapters"]) == 11
    assert nav["chapters"][0][1] == "1. Allgemeines"
    assert nav["chapters"][-1][1] == "11. Erbschafts- und Schenkungssteuern"
    assert nav["forms"][0][1] == "Formular 1"
    names = [n for _, n in nav["chapters"] + nav["forms"]]
    assert "Aktuell" not in names and "Themen" not in names


def test_index_entries_carry_articles():
    entries = be.index_entries(_read("steuer_be_chapter2.html"))
    assert len(entries) == 191
    assert len({e["uuid"] for e in entries}) == len(entries)
    first = entries[0]
    assert first["title"] == "Ansässigkeitsbescheinigung für Privatpersonen"
    assert first["articles"] == ["Art. 4 StG"]
    spouses = next(e for e in entries if e["uuid"].startswith("84c5fc0a"))
    assert spouses["articles"][:2] == ["Art. 7 StG", "Art. 10 StG"]
    forms = be.index_entries(_read("steuer_be_formular1.html"))
    assert len(forms) == 16 and all(not e["articles"] for e in forms)


def test_parse_entry_de_fr():
    de = be.parse_entry(_read("steuer_be_entry_de.html"))
    assert (de["lang"], de["title"], de["date"]) == ("de", "Kryptowährungen", "2026-11-20")
    assert de["body"].startswith("1 Allgemeines\nKryptowährungen wie Bitcoin")
    assert "(vgl. Übersicht auf Coinmarketcap.com)." in de["body"]
    assert de["body"].rstrip().endswith("Fassung vom 20 Nov 2026")
    fr = be.parse_entry(_read("steuer_be_entry_fr.html"))
    assert (fr["lang"], fr["title"], fr["date"]) == ("fr", "Cryptomonnaies", "2026-11-20")


def test_parse_entry_typed_date():
    p = be.parse_entry(_read("steuer_be_entry_typed_date.html"))
    assert p["date"] == "2022-09-09"


def test_doc_id_keyed_on_uuid_per_language():
    s = _scraper()
    entry = {"uuid": KRYPTO, "title": "Kryptowährungen", "articles": ["Art. 19 StG"],
             "groups": ["2. Einkommens- und Vermögenssteuern"]}
    de = s.stub_for(entry, "de", be.page_url(KRYPTO, "de"), be.parse_entry(_read("steuer_be_entry_de.html")))
    fr = s.stub_for(entry, "fr", be.page_url(KRYPTO, "fr"), be.parse_entry(_read("steuer_be_entry_fr.html")))
    assert de["doc_number"] == "BE TaxInfo Kryptowährungen"
    assert s._make_doc_id(de) == "steuer_be_8d643a65c0594d5e_de"
    assert s._make_doc_id(fr) == "steuer_be_8d643a65c0594d5e_fr"
    assert "Art. 19 StG" in de["topics"] and "2. Einkommens- und Vermögenssteuern" in de["topics"]
    assert de["revision"] != fr["revision"]
